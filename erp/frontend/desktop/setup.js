const form = document.getElementById("setup-form");
const address = document.getElementById("api-origin");
const button = document.getElementById("connect-button");
const status = document.getElementById("status");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  status.textContent = "";
  button.disabled = true;

  try {
    if (!window.adinathDesktop?.configureApiOrigin) {
      throw new Error("The secure desktop setup bridge is unavailable. Reinstall the application and try again.");
    }
    await window.adinathDesktop.configureApiOrigin(address.value);
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "The server address could not be saved.";
    button.disabled = false;
    address.focus();
  }
});
