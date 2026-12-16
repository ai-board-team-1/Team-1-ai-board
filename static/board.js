console.log("board.js 실행됨");
// 게시글 목록 조회
async function loadPosts() {
    console.log("loadPosts 실행됨");
    const response = await fetch("/api/posts");
    const data = await response.json();

    const container = document.getElementById("posts-container");

    container.innerHTML = "";

    data.posts.forEach(post => {
        const article = document.createElement("article");

        article.innerHTML = `
            <h3>
                <a href="/posts/${post.id}">${post.title}</a>
            </h3>
            <p>작성자: ${post.author}</p>
            <p>${post.body}</p>
            <p>태그: ${post.tags.join(", ")}</p>
        `;

        container.appendChild(article);
    });
    // 목록이 다 그려지면 미리 잡아 둔 자리를 푼다
    container.classList.remove("loading");
}

// 페이지가 로드되면 게시글 목록 조회
document.addEventListener("DOMContentLoaded", loadPosts);