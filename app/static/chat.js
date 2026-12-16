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

// 도구 이름을 사용자가 알아볼 수 있는 말로 바꿉니다. 여기에 없는 도구는 이름 그대로 보여줍니다.
const TOOL_NAMES = {
  search_posts: "조건 검색",
  semantic_search: "의미 검색",
  get_post: "글 읽기",
  summarize_thread: "댓글 요약",
  detect_duplicate: "중복 확인",
  list_tags: "태그 목록",
  most_commented_posts: "댓글 많은 글",
};

// 에이전트가 답을 찾으며 쓴 도구를 부른 순서대로 보여줍니다.
function addTools(answer, tools) {
  if (!tools || tools.length === 0) return;
  const box = document.createElement("span");
  box.className = "tools";
  box.textContent = `사용한 도구: ${tools.map((name) => TOOL_NAMES[name] ?? name).join(" → ")}`;
  answer.append(box);
}

// 기다리는 동안 몇 초 지났는지 보여줍니다. 돌려주는 함수를 부르면 멈춥니다.
function showSeconds(answer) {
  const seconds = document.createElement("span");
  seconds.setAttribute("aria-hidden", "true"); // 화면 낭독기가 1초마다 읽지 않게 합니다.
  answer.append(seconds);
  const started = Date.now();
  const timer = setInterval(() => {
    seconds.textContent = ` ${Math.floor((Date.now() - started) / 1000)}초`;
  }, 1000);
  return () => clearInterval(timer);
}

// 글 화면이면 보고 있는 글의 ID를, 다른 화면이면 null을 돌려줍니다. 에이전트가 "이 글"이 무엇인지 알게 합니다.
function viewingPostId() {
  return location.pathname === "/post.html" ? new URLSearchParams(location.search).get("id") : null;
}

// 글쓰기 화면이면 지금까지 쓴 글을, 다른 화면이면 null을 돌려줍니다. 전송할 때마다 읽어서 고친 내용도 반영됩니다.
// 작성자 이름은 추천이나 중복 확인에 필요 없어서 보내지 않습니다.
function writingDraft() {
  if (location.pathname !== "/write.html") return null;
  const { title, content, tags } = document.querySelector("#post-form").elements;
  return {
    title: title.value,
    content: content.value,
    tags: tags.value,
    post_id: new URLSearchParams(location.search).get("id"), // 글을 수정할 때만 있습니다.
  };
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
  const stopSeconds = showSeconds(answer);
  try {
    const response = await fetch("/api/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, post_id: viewingPostId(), draft: writingDraft() }),
    });
    const data = await response.json();
    answer.textContent = response.ok ? data.answer : data.error;
    if (response.ok) {
      addSources(answer, data.sources);
      addTools(answer, data.used_tools);
    }
  } catch {
    answer.textContent = "서버에 연결할 수 없습니다.";
  }
  stopSeconds();
  button.disabled = false;
  chatMessages.scrollTop = chatMessages.scrollHeight;
});
