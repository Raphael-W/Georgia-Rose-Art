from app import create_app
import time


def main():
    app = create_app()

    with app.app_context():
        from app.logic import purge_thumbnails, generate_all_thumbnails

        try:
            startTime = time.time()

            purge_thumbnails()
            generate_all_thumbnails()

            app.logger.info(
                f"Thumbnails regenerated successfully in {round(time.time() - startTime, 2)}s"
            )
        except:
            app.logger.exception("There was a problem while regenerating thumbnails")


if __name__ == "__main__":
    main()
