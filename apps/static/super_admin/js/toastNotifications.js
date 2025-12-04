const toastMap = new Map();


function showChatNotification(data, socket) {
  let toastInstance = Toastify({
    text: `
      <div style="display: flex; flex-direction: column; gap: 5px;">
        <span style="color: black;">${data.message}</span>
        <div style="display: flex; justify-content: margin-top: 5px;">
          <button id="accept-btn-${data.patient_id}" style="background: #28a745; color: white; border: none; padding: 5px 10px; border-radius: 3px; cursor: pointer; margin-right:5px;">Accept</button>
          <button id="reject-btn-${data.patient_id}" style="background: #dc3545; color: white; border: none; padding: 5px 10px; border-radius: 3px; cursor: pointer;">Reject</button>
        </div>
      </div>
    `,
    duration: Number(data.remaining_time) * 1000,
    escapeMarkup: false,
    newWindow: false,
    close: false,
    gravity: "top",
    position: "right",
    stopOnFocus: true,
    style: {
      background: "white",
    },
    onClick: function() {}
  });

  toastInstance.showToast();

  toastMap.set(data.patient_id, toastInstance);


  setTimeout(() => {
    let acceptBtn = document.getElementById(`accept-btn-${data.patient_id}`);
    let rejectBtn = document.getElementById(`reject-btn-${data.patient_id}`);

    if (acceptBtn) {
      acceptBtn.addEventListener("click", function () {
        socket.send(
          JSON.stringify({ type: "accept_request", patient_id: data.patient_id })
        );
        toastInstance.hideToast();  
        if (window.location.pathname !== "/admin/support") {
          setTimeout(() => {
            window.location.replace("/admin/support");
          }, 1000);
        }
      });
    }

    if (rejectBtn) {
      rejectBtn.addEventListener("click", function () {
        socket.send(
          JSON.stringify({ type: "reject_request", patient_id: data.patient_id })
        );
        toastInstance.hideToast();
      });
    }
  }, 500);

  return toastInstance;

}


function showChatAcceptedNotification(message) {
  Toastify({
        text: `${message}`,
        duration: 5000,
        gravity: "top",
        position: "right",
        style: {
          background: "linear-gradient(to right, #1cc88a, #1cc88a)",

        }
    }).showToast();

}

function showDisputeNotification(name) {
  Toastify({
        text: `Dispute Raised: ${name} raised a dispute`,
        duration: 8000,
        gravity: "top",
        position: "right",
        backgroundColor: "linear-gradient(to right, #ff416c, #ff4b2b)",
        onClick: function() {
            window.location.href = "/admin/dispute";
        }
    }).showToast();

}

export { showChatNotification, showDisputeNotification, toastMap, showChatAcceptedNotification };
