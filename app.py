"""Flask 앱을 만들고 API와 화면을 등록한다."""
from flask import Flask

from api import agent, ai, posts, rag as rag_api

app = Flask(__name__, static_folder="static", static_url_path="")
app.register_blueprint(posts.bp)
app.register_blueprint(ai.bp)
app.register_blueprint(rag_api.bp)
app.register_blueprint(agent.bp)


@app.get("/")
def index():
    return app.send_static_file("index.html")


if __name__ == "__main__":
    app.run(debug=True)
