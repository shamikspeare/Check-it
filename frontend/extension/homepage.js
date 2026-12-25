// Runs on the Check it homepage. It tells the page that the extension is installed, and opens the dashboard for its button.

document.documentElement.dataset.checkIt = "installed";
document.addEventListener("check-it:open-dashboard", () => chrome.runtime.sendMessage({ to: "background", type: "openDashboard" }));
