const fileInput = document.getElementById('pet_refs');
const fileUploadButton = document.getElementById('upload_refs_button')
const previewContainer = document.getElementById('preview_container');
const fullContainer = document.getElementById('full_container');
const photoErrorMsg = document.getElementById("error_msg");
const formEl = document.getElementById('commission_form');
const submitErrorContainer = document.getElementById("submit_error_container");

let selectedPhotos = [];
let removedPhotos = [];
let selectedSubmissionPhoto = null;

const fileLimit = 20;
const readonly = document.currentScript.getAttribute('readonly') === "True";
const dataPresent = document.currentScript.getAttribute('data_present') === "True";
const admin = document.currentScript.getAttribute('admin') === "True";
let serverFileCount = previewContainer.children.length;

let selectedReference = document.currentScript.getAttribute('selected_reference') || null;

if (dataPresent) {
  var submissionInput = document.getElementById('final_submission');
  var submissionInputButton = document.getElementById('upload_submission_button');
  var submissionPhotoCanvas = document.getElementById('photo_canvas');
  var removeSubmissionButton = document.getElementById("remove_submission");
}

let DESTINATION = '/api/commission/submit';

function displayError(error) {
  if (submitErrorContainer) {
    submitErrorContainer.innerHTML = `<p>${error}</p>`;
  }
}

function clearErrors() {
  if (submitErrorContainer) {
    submitErrorContainer.innerHTML = ``;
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

      const progress_label = document.createElement("p");
      progress_label.className = "progressLabel";
      progress_label.innerHTML = "Sending...";
      progress_label.id = "progressLabel";
      element.classList.add("progress");
      element.appendChild(progress_label);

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
  const loading_text = element.querySelector("#progressLabel");

  if (show) {
      text.style.display = "none";
      spinner.style.display = "inline-block";
      loading_text.style.display = "block";
  } else {
      text.style.display = "inline-block";
      spinner.style.display = "none";
      loading_text.style.display = "none";
  }
}

function disableInputs() {
  fileInput.disabled = true;

  fileUploadButton.classList.add("disabled");
  if (dataPresent) {
      submissionInputButton.classList.add("disabled");
  }

  document.querySelectorAll('button').forEach(el => {
    el.disabled = true;
    el.classList.add("disabled");
  });

  const submitButton = document.getElementById("submit_form");
  submitButton.classList.add("disabled");
}

function enableInputs() {
  fileInput.disabled = false;
  fileUploadButton.classList.remove("disabled");

  if (dataPresent) {
      submissionInputButton.classList.remove("disabled");
  }

  document.querySelectorAll('button').forEach(el => {
    el.disabled = false;
    el.classList.remove("disabled");
  });

  const submitButton = document.getElementById("submit_form");
  submitButton.classList.remove("disabled");
}

function enableLoadState() {
    disableInputs()
    const submitButton = document.getElementById("submit_form");
    setSpinner(submitButton, true);
}

function disableLoadState() {
    enableInputs()
    const submitButton = document.getElementById("submit_form");
    setSpinner(submitButton, false);

}

fileInput.addEventListener('change', e => {
  const newFiles = Array.from(e.target.files);
  selectedPhotos = selectedPhotos.concat(newFiles);

  newFiles.forEach((file, index) => {
  const reader = new FileReader();
    reader.onload = e => {
      const new_reference = document.createElement(admin ? 'a': 'div');
      new_reference.className = 'previewImage';
      if (admin) {
        new_reference.onclick = () => selectReference(index.toString());
      }
      else {
        new_reference.className += " static"
      }
      new_reference.id = index.toString();
      new_reference.innerHTML = `
        <img src="${e.target.result}" alt="preview">
        <button type='button' class="removeBtn removeUserReference">×</button>`;

      if (admin) new_reference.innerHTML += '<a class="chosenReference" style="visibility: hidden;">Selected</a>';

      previewContainer.appendChild(new_reference);
      new_reference.querySelector('.removeUserReference').addEventListener('click', (e) => {
        e.stopPropagation();
        removeUserReference(index.toString());
      });
    };
    reader.readAsDataURL(file);
  });
  updatePreview();
});

if (dataPresent) {
  submissionInput.addEventListener('change', e => {
    if (e.target.files.length > 0) {
      selectedSubmissionPhoto = e.target.files[0];
      const reader = new FileReader();
      reader.onload = e => {
        const img = new Image();
        img.onload = () => {
          submissionPhotoCanvas.innerHTML = "";
          img.classList.add("loaded")
          submissionPhotoCanvas.appendChild(img);

          submissionInputButton.innerText = 'Select new photo';
          removeSubmissionButton.classList.remove('disabled');
        };

        img.src = e.target.result;
        img.alt = "preview";
      };
      reader.readAsDataURL(selectedSubmissionPhoto);
    }
  })
}

function updatePreview() {
  let numOfPhotos = (serverFileCount - removedPhotos.length) + selectedPhotos.length;
  if (numOfPhotos === 0) {
    fullContainer.classList.add("empty");
  }

  else {
    fullContainer.classList.remove("empty");
  }

  if (numOfPhotos > fileLimit) {
    photoErrorMsg.innerHTML = `<p>You can only upload a maximum of ${fileLimit} photos. Please remove ${numOfPhotos - fileLimit} photo(s)</p>`;
  }

  else {
    clearErrors();
  }
}

function removeUserReference(index) {
  selectedPhotos.splice(index, 1);
  document.getElementById(index).remove();

  const dataTransfer = new DataTransfer();
  selectedPhotos.forEach(f => dataTransfer.items.add(f));
  fileInput.files = dataTransfer.files;
  updatePreview()

  if (selectedReference === index) {
    selectedReference = null;
  }
}

function removeServerReference(id) {
  removedPhotos.push(id);
  document.getElementById(id).remove();
  updatePreview()
  if (selectedReference === id) {
    selectedReference = null;
  }
}

function selectReference(id) {
  if (admin) {
    const referencePhoto = document.getElementById(id);
    for (const elem of fullContainer.querySelectorAll('.chosenReference')) {
      elem.style.visibility = 'hidden';
    }
    if (id !== selectedReference) {
      referencePhoto.querySelector('.chosenReference').style.visibility = 'visible';
      selectedReference = id;
    }
    else {
      selectedReference = null;
    }
  }
}

if (dataPresent && !readonly) {
    removeSubmissionButton.addEventListener("click", event => {
      const image = submissionPhotoCanvas.querySelector('img')
      const id= image.id;
      selectedSubmissionPhoto = null;
      if (id) {
          removedPhotos.push(id);
      }

      const filler = document.createElement('div');
      filler.innerHTML = `<p class="submissionEmpty">No drawing yet</p>`
      filler.style.width  = `100%`;
      filler.style.aspectRatio = `${image.naturalWidth} / ${image.naturalHeight}`;
      filler.style.alignContent = `center`;

      submissionPhotoCanvas.innerHTML = '';
      submissionPhotoCanvas.appendChild(filler);

      submissionInputButton.innerText = 'Select photo';
      removeSubmissionButton.classList.add('disabled');
    });
}

function sendForm() {
    const fd = new FormData();
    for (const [key, value] of new FormData(formEl).entries()) {
      if (key !== 'pet_refs') fd.append(key, value);
    }

    selectedPhotos.forEach((file) => fd.append('pet_refs', file));
    fd.append("removed_photos", JSON.stringify(removedPhotos));

    if (dataPresent) {
      fd.append("submission_photo", selectedSubmissionPhoto);
      fd.append("testimonial_first_name", document.getElementById("testimonial_first_name").value);
      fd.append("testimonial_last_name", document.getElementById("testimonial_last_name").value);
      fd.append("testimonial", document.getElementById("testimonial").value);
    }

    if (admin) {
        fd.append("price", document.getElementById("price").value);
        fd.append("shipping_cost", document.getElementById("shipping_cost").value);
        fd.append("other_paid", document.getElementById("other_paid").value);
        fd.append("payment_note", document.getElementById("payment_note").value);
        fd.append("selected_reference", selectedReference);
    }

    enableLoadState();

    const xhr = new XMLHttpRequest();
    xhr.open('POST', DESTINATION, true);
    xhr.responseType = 'json';

    const progressLabel = document.getElementById("progressLabel")
    xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
            progressLabel.innerText = `Sending... ${Math.round(e.loaded / e.total * 100)}%`
        }
    };

    xhr.upload.onload = () => {
        // All data sent — server is now processing
        progressLabel.innerText = `Processing...`;
    };

    xhr.onload = () => {
      let serverResponse = xhr.response || '{}';

      if (serverResponse.status === "ok" && serverResponse.redirect && (xhr.status >= 200 && xhr.status < 300)) {
        window.location.replace(serverResponse.redirect);
      }

      else if (serverResponse.status === "error" && 'msg' in serverResponse) {
        displayError(serverResponse.msg)
      }

      else {
        displayError("Something went wrong");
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
    
    if (selectedPhotos.length === 0 && !admin) {
      displayError("Please upload at least one photo")
      return;
    }

    if (selectedPhotos.length > fileLimit) {
      displayError(`You can only upload a maximum of ${fileLimit} photos`)
      return;
    }

    return true;
}

if (!dataPresent) {
  document.getElementById("submit_form").addEventListener("click", e => {
      if (preSendChecks(e)) {
          sendForm();
      }
  });
}

else {
  document.getElementById("submit_form").addEventListener("click", e => {
    if (preSendChecks(e)) {
        enableLoadState()
        sendForm();
      }
  });
}

document.querySelectorAll('.open-new-tab').forEach(el => {
  el.addEventListener('click', (e) => {
    e.preventDefault();
    window.open(e.currentTarget.href);
  });
});

document.querySelectorAll('.removeServerReference').forEach(btn => {
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    removeServerReference(btn.parentElement.id);
  });
});