function updateTimelineFromDates(timelineSelector, currentDateOverride) {
    const timelineContainer = document.querySelector(timelineSelector);
    if (!timelineContainer) return;

    const timelineNodes = Array.from(
      timelineContainer.querySelectorAll(".timelineNode")
    );
    if (!timelineNodes.length) return;

    const currentDate = currentDateOverride
      ? new Date(currentDateOverride)
      : new Date();

    const nodeDates = timelineNodes.map(node => new Date(node.dataset.date));

    const minDate = nodeDates[0];
    const maxDate = nodeDates[nodeDates.length - 1];

    const totalRange = maxDate.getTime() - minDate.getTime() || 1;

    // 🔹 Position each node along the line based on its date
    nodeDates.forEach((nodeDate, index) => {
      const fraction =
        (nodeDate.getTime() - minDate.getTime()) / totalRange; // 0 → 1
      const leftPercent = fraction * 100;

      const node = timelineNodes[index];
      node.style.left = leftPercent + "%";
    });

    // 🔹 Set progress position based on "today" (or override)
    const clampedTime = Math.min(
      Math.max(currentDate.getTime(), minDate.getTime()),
      maxDate.getTime()
    );
    const progressFraction =
      (clampedTime - minDate.getTime()) / totalRange;
    const progressPercent = progressFraction * 100;

    timelineContainer.style.setProperty(
      "--progress",
      progressPercent + "%"
    );

    // 🔹 Mark node states
    timelineNodes.forEach((node, index) => {
      const nodeDate = nodeDates[index];
      node.classList.remove("isPast", "isCurrent", "isFuture");

      if (nodeDate.getTime() < clampedTime) {
        node.classList.add("isPast");
      } else if (
        nodeDate.toDateString() == new Date(clampedTime).toDateString()
      ) {
        node.classList.add("isCurrent");
      } else {
        node.classList.add("isFuture");
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    updateTimelineFromDates(".commissionTimeline");
  });