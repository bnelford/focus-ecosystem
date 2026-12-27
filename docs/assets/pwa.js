// Registers the service worker that keeps these pages readable offline. See ../sw.js.
(function () {
  if (!("serviceWorker" in navigator)) return;
  var worker = new URL("../sw.js", document.currentScript.src);
  window.addEventListener("load", function () {
    navigator.serviceWorker.register(worker).catch(function (err) {
      console.warn("Offline support is unavailable:", err);
    });
  });
})();
