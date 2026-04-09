const formEl = document.getElementById('commission_form');
const submitErrorContainer = document.getElementById("submit_error_container");

let DESTINATION = '/api/message/submit';

function displayError(error) {
  if (submitErrorContainer) {
    submitErrorContainer.innerHTML = `<p>${error}</p>`;
  }
}

function setSpinner(element, show) {
  // Wrap the button text if not done yet
  if (!element.querySelector(".btn-text")) {
      const span = document.createElement("span");
      span.className = "btn-text";
      span.innerHTML = element.innerHTML;   // keep all original content
      element.innerHTML = "";
      element.appendChild(span);

      // Inject spinner container
      const spinner = document.createElement("div");
      spinner.className = "btn-spinner";
      spinner.style.display = "none"; // hidden by default
      spinner.innerHTML = `
          <svg width="18" height="18" viewBox="0 0 24 24" fill="white" xmlns="http://www.w3.org/2000/svg">
              <style>
                  .spinner_aj0A { transform-origin: center; animation: spinner_KYSC .75s infinite linear; }
                  @keyframes spinner_KYSC { 100% { transform: rotate(360deg); } }
              </style>
              <path d="M12,4a8,8,0,0,1,7.89,6.7A1.53,1.53,0,0,0,21.38,12h0a1.5,1.5,0,0,0,1.48-1.75,11,11,0,0,0-21.72,0A1.5,1.5,0,0,0,2.62,12h0a1.53,1.53,0,0,0,1.49-1.3A8,8,0,0,1,12,4Z" class="spinner_aj0A"/>
          </svg>
      `;
      element.appendChild(spinner);
  }

  const text = element.querySelector(".btn-text");
  const spinner = element.querySelector(".btn-spinner");

  if (show) {
      text.style.display = "none";
      spinner.style.display = "inline-block";
  } else {
      text.style.display = "inline-block";
      spinner.style.display = "none";
  }
}

function disableButtons() {
  const submitButton = document.getElementById("submit_form");
  submitButton.classList.add("disabled");
}

function enableButtons() {
  const submitButton = document.getElementById("submit_form");
  submitButton.classList.remove("disabled");
}

function enableLoadState() {
    disableButtons()
    const submitButton = document.getElementById("submit_form");
    setSpinner(submitButton, true);
}

function disableLoadState() {
    enableButtons()
    const submitButton = document.getElementById("submit_form");
    setSpinner(submitButton, false);

}

function sendForm() {
    const fd = new FormData();
    for (const [key, value] of new FormData(formEl).entries()) {fd.append(key, value);}

    const xhr = new XMLHttpRequest();
    xhr.open('POST', DESTINATION, true);
    xhr.responseType = 'json';
    xhr.onload = () => {
      let serverResponse = xhr.response || '{}'
      if (serverResponse.status === "ok" && serverResponse.redirect && (xhr.status >= 200 && xhr.status < 300)) {
        window.location.replace(serverResponse.redirect);
      }

      else if (serverResponse.status === "error" && 'msg' in serverResponse) {
        displayError(serverResponse.msg)
      }

      else {
        displayError("Something went wrong")
      }

      disableLoadState();
    };
    xhr.onerror = () => {
        displayError('Network error');
        disableLoadState();
    }
    xhr.ontimeout = () => {
        displayError('Request timed out');
        disableLoadState();
    }
    xhr.send(fd);
}

function preSendChecks(e) {
    e.preventDefault();
    
    // 1) Run native HTML5 validation first
    if (!formEl.checkValidity()) {
      displayError("Please fill out the entire form")
      formEl.reportValidity();
      return;
    }

    return true;
}

document.getElementById("submit_form").addEventListener("click", e => {
      if (preSendChecks(e)) {
          enableLoadState()
          sendForm();
      }
  });
