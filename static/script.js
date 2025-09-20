// Connect to the Socket.IO server on the same origin
const socket = io();

// Where chat messages appear
const chatBox = document.getElementById('chat-box');
const input = document.getElementById('message-input');
const sendBtn = document.getElementById('send-btn');

// Receive messages from server
socket.on('server_message', (payload) => {
  const messageElement = document.createElement('div');
  messageElement.className = 'message';
  messageElement.textContent = payload.data;
  chatBox.appendChild(messageElement);
  chatBox.scrollTop = chatBox.scrollHeight; // auto-scroll
});

// Send a message
function sendMessage() {
  const message = input.value.trim();
  if (message) {
    socket.emit('client_message', { message });
    input.value = '';
  }
}

sendBtn.addEventListener('click', sendMessage);
input.addEventListener('keypress', (e) => {
  if (e.key === 'Enter') sendMessage();
});
