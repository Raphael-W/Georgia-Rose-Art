# Georgia Rose Art
**Please note, this project was originally developed in a private git server, hence the lack of commit history.**
## Contents
- [Tech Stack](#tech-stack)
- [Installation](#installation)
- [Setup](#setup)
  - [Installation](#installation)
  - [Execution](#execution)
  - [NGINX](#nginx)
- [Configurations](#configurations)
- [Database](#database)
  - [Table Schemas](#table-schemas)
  - [Upgrading](#upgrading)
- [Routes](#routes)
  - [Public](#public)
  - [Admin](#admin)
  - [API](#api)
  - [Dev](#dev)
- [File Structure](#file-structure)
- [Jobs](#jobs)
  - [Regen Thumbs](#regen_thumbs)
  - [Backup To R2](#backup_to_r2)
- [Testing](#testing)
- [Security](#security)
  - [Admin Access](#admin-access)
  - [Forms](#forms)

****

## Tech Stack

Georgia Rose Art is a full-stack commission management and portfolio platform. The backend is a Python/Flask application served via Gunicorn behind an NGINX reverse proxy, persisting data to SQLite via SQLAlchemy. The frontend is in JS with integrations to Stripe for payments, Royal Mail for shipping, and Cloudflare R2 for backups. The entire stack runs self-hosted on a Raspberry Pi, with Cloudflare in front as a CDN and reverse proxy providing DDoS protection, caching, and IP forwarding.

### Architecture

```mermaid
flowchart LR
    Browser["Client Browser"]
    CF["Cloudflare\n(CDN + DDoS protection)"]
    RPi["Raspberry Pi\n(self-hosted)"]

    subgraph RPi["Raspberry Pi (self-hosted)"]
        NGINX["NGINX\n(reverse proxy + static cache)"]
        Flask["Gunicorn / Flask\n(Python backend)"]
        DB[(SQLite)]
    end

    Stripe["Stripe\n(payments + webhooks)"]
    Royal["Royal Mail API\n(shipping)"]
    SMTP["SMTP\n(email notifications)"]
    R2["Cloudflare R2\n(instance backups)"]

    Browser --> CF
    CF --> NGINX
    NGINX -->|"dynamic requests"| Flask
    Flask --> DB
    Flask --> Stripe
    Flask --> Royal
    Flask --> SMTP
    Flask -.->|"background job"| R2
```

### Stack

| Layer            | Technologies                                                                                               |
|------------------|------------------------------------------------------------------------------------------------------------|
| Backend          | Python, Flask, SQLAlchemy ORM, Flask-Migrate (Alembic), Flask-Limiter, Flask-Talisman, Flask-WTF, Gunicorn |
| Frontend         | Vanilla JS, jQuery, custom CSS                                                                             |
| Database         | SQLite with SQLAlchemy ORM + Alembic migrations                                                            |
| Image Processing | Pillow, pillow-HEIF, pillow-AVIF                                                                           |
| Payments         | Stripe (Checkout Sessions + server-side webhooks)                                                          |
| Infrastructure   | NGINX, Cloudflare R2 (S3-compatible backup storage)                                                        |
| Integrations     | Royal Mail API, SMTP email                                                                                 |

### Notable Technical Features

#### Device-Based Admin Authentication
Rather than a traditional session store, admin access uses HMAC-signed `device_id` cookies. Each cookie embeds a creation timestamp and is re-issued on every authenticated request to prevent expiry. Device records live in the database so devices can be remotely blocked or revoked.

```mermaid
sequenceDiagram
    actor Admin
    participant Browser
    participant Flask

    Admin->>Browser: Visit /verify/<registration-key>
    Browser->>Flask: POST /api/device/register<br/>(+ existing device_id from localStorage, if any)
    Flask->>Flask: Validate registration key
    Flask->>Flask: Create new device record<br/>(or confirm existing)
    Flask-->>Browser: Set signed device_id cookie<br/>(HMAC + timestamp, HTTPOnly)
    Browser->>Browser: Store device_id in localStorage<br/>(new devices only)

    Note over Browser,Flask: Every subsequent admin request
    Browser->>Flask: Request + signed cookie
    Flask->>Flask: Verify HMAC signature + freshness
    Flask-->>Browser: Response + refreshed cookie
```

#### Image Security & Processing Pipeline
Uploaded photos are re-encoded through Pillow before storage, stripping all metadata and any embedded malicious data — only expected pixel data is preserved. HEIF (Apple) and AVIF formats are supported via format-specific plugins and automatically converted to JPEG. Four WebP thumbnails (400, 800, 1200, 2400 px) are generated on demand with UnsharpMask sharpening applied at smaller sizes.

```mermaid
flowchart TD
    Upload["Photo uploaded by client"]
    Validate["Validate format\n(JPEG / HEIF / AVIF)"]
    Reencode["Re-encode via Pillow\n(strip all metadata + EXIF rotate)"]
    Store["Store as JPEG"]
    Thumbs["Generate WebP thumbnails\n(400 / 800 / 1200 / 2400 px)"]
    Discard["Discard file"]

    Upload --> Validate
    Validate -->|"valid"| Reencode
    Validate -->|"invalid"| Discard
    Reencode --> Store
    Store --> Thumbs
```

#### Watermark System
A diagonal, tiled watermark is composited over images using PIL transparency layers. Opacity, rotation, and text are configurable via the admin settings panel, and the result is applied server-side so the original file is never exposed.

#### 404 Security Obscurity
Unauthorised requests to admin routes return `404` instead of `403`, concealing the existence of protected endpoints from enumeration or scanning.

#### Automated Cloudflare R2 Backups
A background job (`jobs/backup_to_r2.py`) tarballs the entire `instance/` folder — excluding regenerable WebP thumbnails — and uploads it to Cloudflare R2 with a 7-backup rolling retention policy.

****
## Setup
### Installation
1. Clone the repository: `git clone https://github.com/Raphael-W/georgia-rose-art.git`
2. From within the project folder, create a virtual environment: `python -m venv venv` and activate it: `source venv/bin/activate`
3. Verify venv is activated using: `which python`. Expect a path to the venv
4. Install requirements: `pip install -r requirements.txt`
5. Create the database: `flask db upgrade`
6. After following the steps below, execute the project. An `.env` file will get created, and both `SECRET_KEY` and `REGISTRATION_KEY` will get generated.
7. You will see an error requesting you to enter values into `.env`. The project will only run once all values in `.env` have been entered

### Execution
There are several methods of running this project, they are outlined below:
#### Development
- For development, it is best to use a `.flaskenv` file. This is used to define how flask should run the project. Below is an example file:
```dotenv
FLASK_APP=app:create_app('DevConfig')
FLASK_ENV=development
FLASK_RUN_PORT=3124
FLASK_RUN_HOST=0.0.0.0
```
- Once this has been created in the **root folder (not in app/)**, it is as simple as running:
```bash
flask run
```
#### Production
- If used for production, **DO NOT RUN WITH FLASK**, instead use `gunicorn` (included in `requirements.txt`). Running with flask should only be done during development and should **never** be exposed to the internet.
```bash
gunicorn "app:create_app('ProdConfig')" --bind 127.0.0.1:8080 --workers 4
```

### NGINX
- When setting up this website with NGINX, certain aliases need to be created so that files such as `robots.txt` can be accessed
- The setup below limits access to just the `static/` folder and allows for files stored in `static/site/` to be accessed from `https://domain/file`
```nginx
server {
    listen       443 ssl;
    listen  [::]:443 ssl;
    server_name  georgiarose.art www.georgiarose.art;

    include snippets/ssl-georgiarose.art.conf;
    root   path/to/repo/app;

    client_max_body_size 200M;
    
    # Try serving static files
    location /static/ {
        expires 30d;
        add_header Cache-Control "public";
        try_files $uri =404;
    }
    
    # Next, try files in /static/site (e.g. .ico)
    location / {
        alias /path/to/repo/app/static/site/;
        try_files $uri @flask;
    }
    
    # Finally send requests to Flask
    location @flask {
        proxy_pass         http://unix:/path/to/repo/georgiarose.sock;
        
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_set_header   CF-Connecting-IP $http_cf_connecting_ip;
    }
}

# Any requests made to a different subdomgain (other than www.) are redirected to root domain
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name *.georgiarose.art;

    include snippets/ssl-georgiarose.art.conf;

    return 301 https://georgiarose.art$request_uri;
}
```

## Configurations
This project uses configurations to allow this project to differentiate between different environments (e.g. development vs production).
<br>Config classes are stored within `config.py`. The differences between the configs are shown below:

|                                    | DevConfig                              | ProdConfig                             | TestConfig                               |
|------------------------------------|----------------------------------------|----------------------------------------|------------------------------------------|
| Debugging                          | <p style="text-align:center;">✅</p>    | <p style="text-align:center;">❌</p>    | <p style="text-align:center;">✅</p>      |
| Cookies require HTTPS              | <p style="text-align:center;">❌</p>    | <p style="text-align:center;">✅</p>    | <p style="text-align:center;">❌</p>      |
| Contact e-mail (for notifications) | `test@domain.com`                      | `contact@domain.com`                   | `test@mailsac.com`                       |
| Database Location                  | <p style="text-align:center;">File</p> | <p style="text-align:center;">File</p> | <p style="text-align:center;">Memory</p> |
| Instance Folder                    | `instance/`                            | `instance/`                            | `<temp location>`                        |


## Database
### Table Schemas
#### commissions:
```SQL
CREATE TABLE IF NOT EXISTS "commissions" (
        id VARCHAR DEFAULT (lower(hex(randomblob(16)))) NOT NULL, 
        collection VARCHAR NOT NULL, 
        email VARCHAR NOT NULL, 
        data TEXT NOT NULL, 
        details TEXT, 
        creation_date VARCHAR NOT NULL, 
        completion_date VARCHAR, 
        first_name VARCHAR DEFAULT ('') NOT NULL, 
        last_name VARCHAR DEFAULT ('') NOT NULL, 
        phone VARCHAR DEFAULT ('') NOT NULL, 
        hide BOOLEAN DEFAULT 0 NOT NULL, 
        price INTEGER DEFAULT 0 NOT NULL, 
        other_paid INTEGER DEFAULT 0 NOT NULL, 
        payment_note TEXT, 
        PRIMARY KEY (id)
);
```
#### photos:
```SQL
CREATE TABLE IF NOT EXISTS "photos" (
        id VARCHAR DEFAULT (lower(hex(randomblob(16)))) NOT NULL, 
        commission_id VARCHAR NOT NULL, 
        type VARCHAR NOT NULL, 
        PRIMARY KEY (id), 
        CONSTRAINT fk_photos_commission_id_commissions FOREIGN KEY(commission_id) REFERENCES commissions (id) ON DELETE CASCADE
);
```
#### verifiedDevices:
```SQL
CREATE TABLE IF NOT EXISTS "verifiedDevices" (
        device_id VARCHAR NOT NULL, 
        registered VARCHAR DEFAULT (datetime('now')) NOT NULL, 
        last_renewed VARCHAR DEFAULT (datetime('now')), 
        dev BOOLEAN DEFAULT 0 NOT NULL, 
        label VARCHAR, 
        block BOOLEAN DEFAULT 0 NOT NULL, 
        PRIMARY KEY (device_id)
);
```
#### events:
```SQL
CREATE TABLE events (
        id INTEGER NOT NULL, 
        action VARCHAR NOT NULL, 
        time DATETIME DEFAULT (datetime('now')) NOT NULL, 
        actor VARCHAR, 
        entity VARCHAR, 
        success BOOLEAN DEFAULT 1 NOT NULL, 
        message VARCHAR, 
        PRIMARY KEY (id)
);
```
#### payments:
```sql
CREATE TABLE IF NOT EXISTS "payments" (
        payment_intent VARCHAR NOT NULL, 
        commission_id VARCHAR NOT NULL, 
        amount INTEGER NOT NULL, 
        full_name VARCHAR NOT NULL, 
        address VARCHAR NOT NULL, 
        email VARCHAR NOT NULL, 
        time DATETIME DEFAULT (datetime('now')) NOT NULL, 
        shipping_cost INTEGER DEFAULT 0 NOT NULL, 
        PRIMARY KEY (payment_intent), 
        CONSTRAINT fk_payments_commission_id_commissions FOREIGN KEY(commission_id) REFERENCES commissions (id) ON DELETE CASCADE
);
```

### Upgrading
- To facilitate upgrading the database model and querying data, this project uses an ORM.
- Should you wish to make changes to the database, they should be made in `app/models.py`.
- Changes (called Migrations) are tracked using a form of version control.
- Create a migration using the following command:
```bash
flask db migrate -m "Describe the change here"
```
- Creating a migration only generates the upgrade (and downgrade) script. They will need to be applied
- **Verify the generated script before upgrading** as they are often incorrect
- Finally, Upgrade the database to the latest version:
```bash
flask db upgrade
```
- Similarly, downgrade using the following:
```bash
flask db downgrade
```


## Routes
For this project, there are five routes: `/public`, `/admin`, `/api`, `/dev` and `/webhook`
### Public
All of these routes are public, and available to anyone.
```
/
/contact
/request
/settings
/guide/reference-photo
/commission/success
/image/<photo-id>

/checkout/<commission_id>
/return

/sitemap.xml
```
The following, while public, are used to register new devices and is only used by admins
```
/verify/<key>
```
### Admin
All of these routes automatically (don't require the `@require_admin` decorator) require the device to send a `device_id` cookie which is used for authentication
<br>All the routes below use the `\admin` prefix
```
/dashboard
/tools

/commission/create
/commission/view/<commission-id>
/commission/edit/<commission-id>
/commission/delete/<commission-id>

/image/<photo-id>
/zip/<commission-id>
```

### API
These routes will only respond to 'POST' requests and should only be used as backend endpoints.
Only some of these routes require authentication (use the wrapper `@require_admin`)
<br>All the routes below use the `\api` prefix
```
/commission/submit
/commission/delete/<commission-id>
/commission/completion/<status>/<commission-id>
/commission/toggle-hide/<commission_id>
/message/submit

/device/register
/device/rename/<device_id>
/device/delete/<device_id>
/device/toggle-block/<device_id>
/device/toggle-dev/<device_id>

/stripe/create-checkout-session/<commission_id>
/stripe/session-status

/update-settings
/watermark

/regenerate-secret-key
/regenerate-registration-key
/toggle-accept-new-devices
```
### Dev
These routes all require the device to send a `device_id` cookie which is used for authentication
Devices can only access if their `dev` column set to `True` in the `VerifiedDevices` table which can only be done manually by updating the value in the database.
<br>All the routes below use the `\dev` prefix
```
/dashboard
/devices
/logs
/settings
/events/<device_id>

/settings/regenerate-secret-key
/settings/regenerate-registration-key

/device/view/<device_id>
/device/delete/<device_id>

```
### Webhook
These routes are exempt from CSRF protection because they are intended for server-to-server webhook requests rather than browser-initiated requests.
<br>Only `POST` requests can be made to these routes (per-route enforcement)
<br>All the routes below use the `\webhook` prefix
```
/stripe
```

## Stripe Payments
All payments are handled using Stripe, allowing clients to pay using their card, Apple Pay, or similar.
- Stripe takes a cut from each payment. For payments in GBP, they take `1.5% + 20p`

### Testing
Since Stripe is a third-party service, it don't have access to `localhost`.
To solve this, install the Stripe CLI.
<br>
Visit https://docs.stripe.com/stripe-cli/install to learn how to install it.
When testing webhooks, you can use the CLI to forward webhook events onto localhost.

1. Use the `stripe login` command to log in to Stripe (only needs to happen once)
2. Use the following command to forward webhook events
```bash
stripe listen --forward-to http://127.0.0.1:3124/webhook/stripe
```


## File Structure
In this section, I will describe key parts of the file structure

### app/
This is where the source code for both the front-end and back-end is stored

### static/
This is where files that should be served publicly are stored. This includes css, js and images

### assets/
This is where files used by the server are stored. These are not publicly available

### instance/
This is where files relating to the specific instance are stored. It is not tracked by git.
<br>
The following things are stored here:
- Logs
- Commission photos
- Database
- Settings

## Jobs
- This is a folder which contains "jobs" which perform a task on the files/server.
- They are mostly too computationally heavy to be executed from `gunicorn` (which has a memory and time limit).
- To execute a task, run the following in the **root directory**, using the **virtual environment**
- The `<job name>` is the `filename` with the `.py` removed
```bash
python -m jobs.<job name>
```

### regen_thumbs
- This script simply purges the `instance/photos` directory of all `.webp` image files (used as thumbnails), and regenerates them
- It's only really useful when the thumbnail algorithm changes
- The execution status is logged

### backup_to_r2
- Uploads a backup of the instance folder to Cloudflare's R2 Storage
- Creates a zip archive, excluding all `.webp` thumbnails (these can be regenerated using the above job)
- Logs are stored in `instance/logs/backup.log`

## Testing
This project includes an extensive testing suite to ensure everything works as expected.
<br>Please note: currently, only the backend is tested, so any changes made should be reflected in the front-end (e.g. name changes, schema updates)
<br>Below are the commands to test this project (must be using the venv)
```bash
#Run all tests
python -m pytest

#Run tests with print/log output
python -m pytest -s

#Run specific test (e.g. test_api.py)
python -m pytest app/tests/routes/test_api.py
```

## Security
### Keys
- Keys are stored in `/.env` (relative to root)

### Admin Access
- Admin access is protected by device authentication via signed cookies.
- Each cookie contains the device id and a timestamp. This can be used to verify the cookie hasn't expired.
- **Important:** If trying to access a protected route using an unauthenticated device, **the server will return a 404 error** (instead of the more appropriate 403 error) in an attempt to keep its existence (and that of any other protected routes) a secret.
- Authenticated non-dev devices will be met with a more typical `403` page if trying to access a `dev/` route
<br><br>Below is the process of authentication:
1. User visits `/verify/<registration-key>`
2. Client sends a `POST` request to `/api/device/register`. If the client has a `device_id` in `localstorage`, this is sent too
3. If the registration key is valid:
   - If the client sent a `device_id`, a check is performed to ensure it is an existent ID (request dropped if not)
   - If no `device_id` was sent, a new ID is generated and stored
4. The server then returns the `device_id` and a **signed** `device_id` cookie
   - The **signed** cookie contains the time of creation
5. If this is a new device (`device_id` was newly created), the client stores this in `localstorage`
6. The **signed** cookie is sent alongside every request, and a fresh one is returned (if a protected route is accessed) to prevent expiration

#### Protecting Routes
- To make a route only accessible to admins/devs, use the `@require_admin(dev=Bool)` decorator.
This should go below the `@route` decorator
- Both the `/admin` and `/dev` routes are set to require admin by default, with the `/dev` route having `dev` set to `True`

### Forms
- Whenever data is sent to `/api/commission/submit`, it is validated using a schema. Any invalid data is discarded
- Photos uploaded as references are re-encoded, meaning only data expected to be in an image is extracted (leaving anything malicious behind)
- Any file that fails the re-encoding stage is discarded
- For all forms, CSRF protection is enabled. This ensures that any requests made are from the website, and nowhere else.
