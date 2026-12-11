"""MongoDB 연결. 다른 모듈은 여기의 db를 가져다 쓴다."""
import os

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
db = MongoClient(os.environ["MONGO_URI"]).get_default_database()
