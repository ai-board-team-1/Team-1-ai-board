const askForm = document.getElementById("ask-form");
const askQuestion = document.getElementById("ask-question");
const askButton = document.getElementById("ask-button");
const askMessage = document.getElementById("ask-message");
const askAnswer = document.getElementById("ask-answer");
const askSources = document.getElementById("ask-sources");

let asking = false;

function clearAskResult() {
    askAnswer.textContent = "";
    askSources.replaceChildren();
    askMessage.textContent = "";
}

function setAsking(value) {
    asking = value;
    askButton.disabled = value;
    askButton.textContent = value ? "답변 중..." : "질문하기";
    askButton.setAttribute("aria-busy", value ? "true" : "false");
}

askForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    if (asking) {
        return;
    }

    const question = askQuestion.value.trim();
    if (!question) {
        askMessage.textContent = "질문을 입력해 주세요.";
        askQuestion.focus();
        return;
    }

    clearAskResult();
    setAsking(true);
    askMessage.textContent = "답변을 준비하는 중입니다.";

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);

    try {
        const response = await fetch("/api/rag/ask", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ question }),
            signal: controller.signal
        });
        const data = await response.json();

        if (!response.ok) {
            askMessage.textContent = data.error || "질문을 처리하지 못했습니다.";
            return;
        }

        if (data.insufficient) {
            askMessage.textContent = "근거를 찾지 못했습니다.";
            return;
        }

        askAnswer.textContent = data.answer || "답변이 비어 있습니다.";
        askMessage.textContent = "";

        (data.sources || []).forEach(source => {
            const item = document.createElement("article");
            item.className = "ask-source";

            const link = document.createElement("a");
            link.href = `/posts/${source.post_id}`;
            link.textContent = source.title || `게시글 ${source.post_id}`;

            item.appendChild(link);
            askSources.appendChild(item);
        });
    } catch (error) {
        if (error.name === "AbortError") {
            askMessage.textContent = "응답 시간이 초과되었습니다. 다시 시도해 주세요.";
        } else {
            askMessage.textContent = "서버와 통신할 수 없습니다. 잠시 후 다시 시도해주세요.";
        }
        askAnswer.textContent = "";
        askSources.replaceChildren();
    } finally {
        clearTimeout(timeout);
        setAsking(false);
    }
});