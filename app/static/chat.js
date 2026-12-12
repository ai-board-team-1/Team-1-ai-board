// 모든 페이지 오른쪽 아래에 문어 버튼을 띄우고, 누르면 AI 질문창을 엽니다.
// 아래는 우리가 쓴 고정 HTML이라 그대로 넣어도 안전합니다. 사용자가 쓴 글은 textContent로 넣습니다.
document.body.insertAdjacentHTML("beforeend", `
  <button id="chat-button" aria-label="AI에게 질문하기" aria-expanded="false" aria-controls="chat">
    <img src="/octopus.webp" alt="">
  </button>
  <dialog id="chat" aria-labelledby="chat-title">
    <div class="chat-top">
      <h2 id="chat-title">AI에게 질문하기</h2>
      <button id="chat-close" aria-label="닫기">✕</button>
    </div>
    <div id="chat-messages" aria-live="polite">
      <p class="answer">안녕하세요! 궁금한 것을 물어보세요.</p>
    </div>
    <form id="chat-form">
      <input name="question" placeholder="질문을 입력하세요" aria-label="질문" autocomplete="off" required autofocus>
      <button class="button">전송</button>
    </form>
  </dialog>
`);

const chat = document.querySelector("#chat");
const chatButton = document.querySelector("#chat-button");
const chatMessages = document.querySelector("#chat-messages");

function openChat() {
  chat.show();
  chatButton.setAttribute("aria-expanded", "true");
}

function closeChat() {
  chat.close();
  chatButton.setAttribute("aria-expanded", "false");
  chatButton.focus();
}

// 문어를 누르면 열고, 열려 있을 때 다시 누르면 닫습니다.
chatButton.addEventListener("click", () => (chat.open ? closeChat() : openChat()));
document.querySelector("#chat-close").addEventListener("click", closeChat);
chat.addEventListener("keydown", (event) => {
  // 한글을 조합하는 중에 누른 Esc는 글자 입력 취소이므로 창을 닫지 않습니다.
  if (event.key === "Escape" && !event.isComposing) closeChat();
});

// 대화창에 말풍선을 추가합니다. type은 "question" 또는 "answer"입니다.
function addMessage(type, text) {
  const message = document.createElement("p");
  message.className = type;
  message.textContent = text;
  chatMessages.append(message);
  chatMessages.scrollTop = chatMessages.scrollHeight; // 맨 아래로 스크롤
  return message;
}

// 답변 말풍선 안에 근거가 된 글의 링크를 붙입니다. 제목은 사용자가 쓴 글이라 textContent로 넣습니다.
function addSources(answer, sources) {
  if (!sources || sources.length === 0) return;
  const box = document.createElement("span");
  box.className = "sources";
  box.textContent = "참고한 글";
  for (const source of sources) {
    const link = document.createElement("a");
    link.href = `/post.html?id=${encodeURIComponent(source.id)}`;
    link.textContent = source.title;
    box.append(link);
  }
  answer.append(box);
}

document.querySelector("#chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = event.target.elements.question;
  const button = event.target.querySelector("button");
  const question = input.value.trim();
  if (!question || button.disabled) return;
  addMessage("question", question);
  input.value = "";

  // 답변이 올 때까지 안내 문구를 보여주고, 같은 자리에 답변을 넣습니다.
  button.disabled = true;
  const answer = addMessage("answer", "답변을 쓰고 있어요…");
  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();
    answer.textContent = response.ok ? data.answer : data.error;
    if (response.ok) addSources(answer, data.sources);
  } catch {
    answer.textContent = "서버에 연결할 수 없습니다.";
  }
  button.disabled = false;
  chatMessages.scrollTop = chatMessages.scrollHeight;
});
