import { showDisputeNotification } from "./toastNotifications.js";
import { setNotificationCount } from "./helper.js"

const eventSource = new EventSource("/core/disputes");

eventSource.onmessage = function (event) {
    let data = JSON.parse(event.data);
    setTimeout(function() {
        if (data?.patient_name){
            showDisputeNotification(data.patient_name);
        }
        setNotificationCount(data.notification_count)

       
    }, 500);

};

eventSource.onerror = function () {
    console.error("Error receiving dispute messages. Reconnecting...");

};

window.addEventListener("beforeunload", () => {
    eventSource.close();
});
