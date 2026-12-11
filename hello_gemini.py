from dotenv import load_dotenv
import os
from google import genai
# .env 파일에 저장된 환경변수를 불러온다. 
load_dotenv()
# gemeni api와 통신하기 위한 client 객체를 생성한다. 
# api key는 환경변수 gemeni_api_key에서 자동으로 읽는다.  
client = genai.Client()
# gemeni 모델에 콘텐츠 생성 요청을 보내고, 
# 반환된 응답 객체를 response 변수에 저장한다.   
response = client.models.generate_content(
    model=os.getenv("GEMINI_MODEL"),
    contents="게시판에 AI 도우미가 있으면 좋은 점을 한 문장으로 말해줘.",
)
# 응답 객체의 Text 속성에 저장된 생성 결과를 출력한다. 
print(response.text)
print("사용 모델:", os.getenv("GEMINI_MODEL"))
print("AI의 답:", response.text)
print("보낸 토큰:", response.usage_metadata.prompt_token_count)
print("받은 토큰:", response.usage_metadata.candidates_token_count)
print("총 토큰:", response.usage_metadata.total_token_count)
