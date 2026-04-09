const gallery = document.getElementById("gallery");
const wall = new Freewall("#gallery");

function onImageReady(img, successCallback, errorCallback) {
  // Already finished loading (success OR error)
  if (img.complete) {
    if (img.naturalWidth > 0) {
      successCallback();
    } else {
      errorCallback();
    }
    return;
  }

  // Not finished yet — wait for events
  img.addEventListener("load", successCallback, { once: true });
  img.addEventListener("error", errorCallback, { once: true });
}

function preloadLargeImageOnHover(artworkDiv) {
    const divImageURL = artworkDiv.querySelector("img").src
    const loadImageURL = divImageURL.split('?')[0]

    artworkDiv.addEventListener('mouseenter', () => {
        const img = new Image();
        img.src = loadImageURL;
    });
}

function attachImageLoadHandlers(resetWall) {
  const drawings = gallery.querySelectorAll(".artwork")

  function success(div) {
    const img = div.querySelector("img");
    img.classList.add("loaded");
    div.classList.remove("loading");
  }

  function failure(div) {
    div.classList.add("remove");
    resetWall();
  }

  drawings.forEach(drawing => {
    const img = drawing.querySelector("img");
    onImageReady(img, () => success(drawing), () => failure(drawing));
    preloadLargeImageOnHover(drawing)

  });
}

function setFrameWidthAttribute(width) {
  const drawings = gallery.querySelectorAll(".artwork");
  drawings.forEach(drawing => {
    drawing.style.setProperty('--width-px', width + "px");
  });
}

function calculateCellWidth() {
  const isMobile = (window.innerWidth / window.innerHeight) < 0.74;
  return isMobile ? ((gallery.clientWidth - 45) / 2) : 280;
}


function updateWall() {
  const cellWidth = calculateCellWidth()
  document.documentElement.style.setProperty('--artwork-width', cellWidth + 'px');
  setFrameWidthAttribute(cellWidth);

  wall.reset({
    selector: ".artwork",
    cellW: cellWidth,
    cellH: 'auto',
    gutterX: 0,
    gutterY: 0,
    onResize: updateWall,
  });

  wall.fitWidth();
}

// init Freewall
$(function () {
  updateWall();

  gallery.classList.add("loaded");

  function resetWall() {
    wall.refresh();
    wall.fitWidth();
  }

  attachImageLoadHandlers(resetWall);
});