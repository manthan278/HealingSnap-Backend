import {
  showChatNotification,
  toastMap,
  showChatAcceptedNotification,
} from "./toastNotifications.js";
import { getFormattedDate } from "./helper.js";

let socket = null;
let reconnectInterval = 8000;
let wsUrl = `${window.location.protocol === "https:" ? "wss" : "ws"}://${
  window.location.host
}/ws/support-chat`;
let imageInput = document.getElementById("imageInput");
let fileInput = document.getElementById("fileInput");
let isChatting = false;
let sendMsgButton = document.getElementById("sendMsg");


async function connectWebSocket(token) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    console.log("WebSocket is already connected");
    return;
  }

  localStorage.setItem("ws_token", token);

  socket = new WebSocket(`${wsUrl}?token=${token}`);

  socket.onopen = function () {
    console.log("WebSocket Connected");
  };

  socket.onmessage = function (event) {
    let data = JSON.parse(event.data);
    if (data.type === "new_patient") {
      showChatNotification(data, socket);
    } else if (data.type === "room_created") {
      startChat(data.patient_id, data.user, data.thread_id);
      isChatting = true;
    } else if (data.type === "message") {
      if (data.file) {
        const fileExtension = data.file.split(".").pop().toLowerCase();
        if (fileExtension === "pdf") {
          let file_name = data.file.split("/").pop();
          displayFile(file_name, data.file, "incoming");
        } else {
          setImage(data.file, "incoming");
        }
      } else {
        displayMessage(data.message, "incoming");
      }
    } else if (data.type === "ongoing_chat") {
      toastMap.forEach((instance) => instance.hideToast());
      toastMap.clear();
      console.log(isChatting);

      if (!isChatting) {
        showChatAcceptedNotification(data?.message);
      }
    } else if (data.type === "chat_request_cancelled") {
      let cancelled_id = data.message.patient_id;
      const toastInstance = toastMap.get(cancelled_id);
      if (toastInstance) {
        toastInstance.hideToast();
        toastMap.delete(cancelled_id);
      }
      if (data.message?.message) {
        showChatAcceptedNotification(data?.message?.message);
      }
    } else if (data.type === "set_thread") {
      setThreadId(data.message);
    } else {
      endChat(data.message);
    }
  };

  socket.onclose = function (event) {
    console.log("WebSocket Disconnected", event.reason);
    socket = null;
    setTimeout(() => connectWebSocket(token), reconnectInterval);
  };
  socket.onclose = function (event) {
    console.log("WebSocket Disconnected", event.reason);
    socket = null;
  };

  socket.onerror = function (error) {
    console.error("WebSocket Error", error);
  };
}

function setThreadId(data) {
  console.log(data);
  const patientId = data.patient_id;
  console.log(data.patient_id);
  const threadId = data.thread_id;
  const button = document.getElementById(patientId);
  const messageButton = $(`[data-patient-id='${patientId}']`).filter(
    function () {
      return (
        !$(this).attr("data-thread-id") ||
        $(this).attr("data-thread-id") === "null"
      );
    }
  );

  if (messageButton.length > 0) {
    messageButton.attr("data-thread-id", threadId);
  }
  if (button) {
    button.setAttribute("data-thread-id", threadId);
  } else {
    console.log("Button not found for patientId:", patientId);
  }
}

function startChat(patientId, user, thread_id) {
  document
    .getElementById("message-input")
    .setAttribute("data-patient-id", patientId);
  document
    .getElementById("message-input")
    .setAttribute("data-thread-id", thread_id);

  document
    .getElementById("imageInput")
    .setAttribute("data-patient-id", patientId);
  document
    .getElementById("fileInput")
    .setAttribute("data-patient-id", patientId);
  document
    .getElementById("confirmLeave")
    .setAttribute("data-patient-id", patientId);

  if (
    window.location.pathname + window.location.search !==
    `/admin/support?patientId=${patientId}`
  ) {
    window.location.replace(`/admin/support?patientId=${patientId}`);
  }

  const chatList = document.querySelector(".patients-list");

  let fullName = user.full_name
    ? user.full_name.charAt(0).toUpperCase() +
      user.full_name.slice(1).toLowerCase()
    : "Unknown";

  let newButton = document.createElement("button");
  newButton.classList.add("chat-list-user", "active");
  newButton.id = patientId;

  newButton.setAttribute("data-thread-id", thread_id);

  let img = document.createElement("img");
  img.src = user.profile_url
    ? user.profile_url
    : "/static/super_admin/images/ic_empty_profile_new.jpg";

  let h5 = document.createElement("h5");
  h5.innerText = fullName;

  let infoDiv = document.createElement("div");
  infoDiv.classList.add(
    "d-flex",
    "align-items-center",
    "patient-name-date",
    "justify-content-between"
  );
  newButton.appendChild(img);

  let dateSpan = document.createElement("span");
  dateSpan.textContent = user.thread_date_time;

  infoDiv.appendChild(h5);
  infoDiv.appendChild(dateSpan);

  let memberSpan = document.createElement("small");
  memberSpan.classList.add("text-secondary");
  memberSpan.textContent = user.member;
  memberSpan.style.alignSelf = "baseline";
  memberSpan.style.alignItems = "start";
  memberSpan.textContent = "Agent: " + user.member;

  let patientInfoDiv = document.createElement("div");
  patientInfoDiv.classList.add("patient-info");

  patientInfoDiv.appendChild(infoDiv);
  patientInfoDiv.appendChild(memberSpan);

  newButton.appendChild(patientInfoDiv);

  chatList.prepend(newButton);

  // let existingButton = newButton;

  // // Trigger click on the button
  // if (existingButton) {
  //     existingButton.click();
  // }
}

function endChat(message) {
  $("#leaveChat").addClass("d-none");
  $(".chat-input-box").addClass("d-none");
  $("#end-message").text(message);

  setTimeout(function () {
    const url = new URL(window.location.href);
    url.search = "";
    window.history.replaceState({}, document.title, url.toString());
  }, 1500);
}

function getCookie(name) {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);

  if (parts.length === 2) return parts.pop().split(";").shift();
  return null;
}

function sendMessage(message, patientId, file = null, file_name = null) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    const data = JSON.stringify({
      type: "message",
      message: message,
      receiver_id: patientId,
      file: file,
      fileName: file_name,
    });
    socket.send(data);
    if (message) {
      displayMessage(message, "outgoing");
    }
  } else {
    console.error("WebSocket is not connected");
  }
}

function displayMessage(message, type, timestamp = null, prepend = false) {
  const chatContainer = document.getElementById("chat-container");
  if (!chatContainer) return;

  const messageDiv = document.createElement("div");
  messageDiv.classList.add("message", type);

  const datetimeDiv = document.createElement("div");
  datetimeDiv.classList.add("message-time");
  datetimeDiv.textContent = getFormattedDate(timestamp);

  const messageContentDiv = document.createElement("div");
  messageContentDiv.classList.add("message-text");
  messageContentDiv.textContent = message;

  messageDiv.appendChild(datetimeDiv);
  messageDiv.appendChild(messageContentDiv);

  if (prepend) {
    chatContainer.prepend(messageDiv);
  } else {
    chatContainer.appendChild(messageDiv);
    chatContainer.scrollTop = chatContainer.scrollHeight;
  }
}

// multiple image upload in the chat
function handleImageUpload(event) {
  const files = event.target.files;
  var patientId = $("#imageInput").data("patient-id");
  if (files.length > 5) {
    alert("You can only upload up to 5 images.");
    event.target.value = "";
    return;
  }
  Array.from(files).forEach((file, index) => {
    if (file.size > 2 * 1024 * 1024) {
      alert("Each image must be less than 2MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = function (e) {
      sendMessage("", patientId, e.target.result, file.name);
      setImage(e.target.result, "outgoing");
    };
    reader.readAsDataURL(file);
  });
}
$(document).on("click", ".img-thumbnail", function () {
  const imgSrc = $(this).attr("src");
  $("#modalImage").attr("src", imgSrc);
  $("#imageModal").modal("show");
});

function setImage(imageSrc, type, prepend = false, timestamp = null) {
  const chatContainer = document.getElementById("chat-container");
  const img = document.createElement("img");
  img.src = imageSrc;
  img.classList.add("img-thumbnail", "m-2", "chat-image-uploaded");
  img.style.maxWidth = "200px";
  img.setAttribute("data-id", Date.now());

  const datetimeDiv = document.createElement("div");
  datetimeDiv.classList.add("message-time");
  datetimeDiv.textContent = getFormattedDate(timestamp);

  const messageDiv = document.createElement("div");
  messageDiv.classList.add("message", type);
  messageDiv.appendChild(datetimeDiv);
  messageDiv.appendChild(img.cloneNode(true));
  if (prepend) {
    chatContainer.prepend(messageDiv);
  } else {
    chatContainer.appendChild(messageDiv);
  }

  setTimeout(() => {
    chatContainer.scrollTop = chatContainer.scrollHeight;
  }, 50);

  
}

function handleFileUpload(event) {
  const file = event.target.files[0];
  let patientId = $("#fileInput").data("patient-id");

  if (!file) return;
  if (file.size > 2 * 1024 * 1024) {
    alert("Pdf must be less than 2MB.");
    return;
  }
  const reader = new FileReader();
  reader.onload = function (e) {
    const fileData = e.target.result; // Base64 data
    sendMessage("", patientId, e.target.result, file.name);

    const blob = base64ToBlob(fileData);
    const blobUrl = URL.createObjectURL(blob);
    displayFile(file.name, blobUrl, "outgoing");
  };
  reader.readAsDataURL(file);
}

function base64ToBlob(base64) {
  const arr = base64.split(",");
  const mime = arr[0].match(/:(.*?);/)[1];
  const byteString = atob(arr[1]);
  const arrayBuffer = new Uint8Array(byteString.length);

  for (let i = 0; i < byteString.length; i++) {
    arrayBuffer[i] = byteString.charCodeAt(i);
  }

  return new Blob([arrayBuffer], { type: mime });
}

function displayFile(
  fileName,
  fileDataOrUrl,
  type,
  prepend = false,
  timestamp = null
) {
  const chatContainer = document.getElementById("chat-container");
  const link = document.createElement("a");

  link.textContent = fileName;
  link.href = fileDataOrUrl;

  link.target = "_blank";

  const datetimeDiv = document.createElement("div");
  datetimeDiv.classList.add("message-time");
  datetimeDiv.textContent = getFormattedDate(timestamp);

  const messageDiv = document.createElement("div");
  messageDiv.classList.add("message", type);
  messageDiv.appendChild(datetimeDiv);
  messageDiv.appendChild(link.cloneNode(true));
  if (prepend) {
    chatContainer.prepend(messageDiv);
  } else {
    chatContainer.appendChild(messageDiv);
  }
}

if (imageInput) {
  imageInput.addEventListener("change", handleImageUpload);
}

if (fileInput) {
  fileInput.addEventListener("change", handleFileUpload);
}

if (sendMsgButton) {
  sendMsgButton.addEventListener("click", function () {
    const messageInput = document.getElementById("message-input");

    if (messageInput) {
      if (messageInput.value.trim() !== "") {
        let patientId = messageInput.getAttribute("data-patient-id");
        sendMessage(messageInput.value, patientId);
        messageInput.value = "";
      }
    }
  });
}


document.addEventListener("DOMContentLoaded", async function () {
  const messageInput = document.getElementById("message-input");

  if (messageInput) {
    messageInput.addEventListener("keypress", function (event) {
      if (event.key === "Enter" && messageInput.value.trim() !== "") {
        let patientId = messageInput.getAttribute("data-patient-id");
        sendMessage(messageInput.value, patientId);
        messageInput.value = "";
      }
    });
  }

  let token = getCookie("user_token");
  let isConnected = localStorage.getItem("ws_connected") === "true";

  connectWebSocket(token);

  // confirm modal on the url
  const menu = document.getElementById("accordionSidebar");
  const logOut = document.getElementById("userDropdown");
  const confirmButton = document.getElementById("confirmLeave");
  menu.addEventListener("click", function (event) {
    const link = event.target.closest("a");
    if (!link) return;

    event.preventDefault();

    const isAdminPage = window.location.pathname.includes("/admin/support");

    if (isAdminPage && isChatting) {
      confirmButton.dataset.href = link.href;
      $("#confirmModal").modal("show");
    } else {
      window.location.href = link.href;
    }
  });

  logOut.addEventListener("click", function (event) {
    event.preventDefault();

    const link = event.target.closest("a");
    if (!link) return;

    const isAdminPage = window.location.pathname.includes("/admin/support");

    if (isAdminPage && isChatting) {
      confirmButton.dataset.href = link.href;
      $("#confirmModal").modal("show");
    }
  });

  if (confirmButton) {
    confirmButton.addEventListener("click", function () {
      let patientId = this.getAttribute("data-patient-id");
      $("#leaveChat").addClass("d-none");
      socket.send(JSON.stringify({ type: "chat-end", receiver_id: patientId }));
      isChatting = false;
      setTimeout(function () {
        if (this.dataset?.href) {
          window.location.href = this.dataset.href;
        } else {
          const url = new URL(window.location.href);
          url.search = "";
          window.history.replaceState({}, document.title, url.toString());
          location.reload();
        }
      }, 500);
    });
  }
});

export { displayFile, setImage, displayMessage };
