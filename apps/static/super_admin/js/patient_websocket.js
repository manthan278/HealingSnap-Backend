// Global WebSocket variable
var ws;
var isChatRequested = false; // Ensure chat request is sent only once
var new_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhMTBkOGY2Yy0wYzRmLTQ0N2MtOGUyOC1jMjk3NDRjMzNjZGYiLCJyb2xlIjoicGF0aWVudCIsImV4cCI6MTc0MjIwNDUyOH0.nv8dh7ZcjcTcNrvtP-KdFhSb40rwQWXccNiw1eaXmHI";
var user_role = "patient";

// Function to establish WebSocket connection
function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        console.log("WebSocket already connected or connecting.");
        return;
    }

    ws = new WebSocket(`ws://127.0.0.1:8000/ws/support-chat?token=${new_token}`);

    ws.onopen = function () {
        console.log("WebSocket connected.");
        sendChatRequest(); // Ensure chat request is sent after connection is established
    };

    ws.onmessage = function (event) {
        console.log("New WebSocket message:", event.data);
    };

    ws.onclose = function () {
        console.log("WebSocket connection closed.");
        isChatRequested = false; // Reset flag so chat request can be sent on next connection
        ws = null; // Reset WebSocket reference to prevent reuse of a closed connection
    };

    ws.onerror = function (error) {
        console.error("WebSocket error:", error);
    };
}

// Function to send chat request
function sendChatRequest() {
    if (ws && ws.readyState === WebSocket.OPEN) {
        if (!isChatRequested) {
            let message = {
                action: "support_chat_request",
                user_role: user_role, // Sending user role if needed
                message: "User has requested a chat."
            };
            ws.send(JSON.stringify(message));
            console.log("Chat request sent:", message);
            isChatRequested = true; // Set flag so request is not sent multiple times
        } else {
            console.log("Chat request already sent, skipping duplicate request.");
        }
    } else {
        console.log("WebSocket is not connected");
        connectWebSocket(); // If WebSocket is not connected, connect first
    }
}

// Button click pe WebSocket connect kare aur chat request bheje
document.addEventListener("DOMContentLoaded", function () {
    console.log("DOM Loaded, adding event listener.");

    const chatBtn = document.querySelector("#chatRequestBtn");
    if (chatBtn) {
        chatBtn.addEventListener("click", function (event) {
            console.log("Button Clicked!");
            event.preventDefault(); // Prevent default link behavior

            if (!ws || ws.readyState !== WebSocket.OPEN) {
                connectWebSocket(); // Sirf tabhi connect karein jab WebSocket closed ho
            } else {
                sendChatRequest(); // Agar already connected hai toh sirf request bheje
            }
        });
    }
});
