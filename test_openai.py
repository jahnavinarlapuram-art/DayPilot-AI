
from google import genai
from dotenv import load_dotenv
import os

print("DayPilot AI is starting...")

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("Gemini API key not found!")
else:
    print("Gemini API key loaded successfully!")

    client = genai.Client(api_key=api_key)

    print("Connecting to Gemini...")

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents="Introduce yourself as DayPilot AI."
    )

    print("\nDayPilot AI Response:")
    print(response.text)
