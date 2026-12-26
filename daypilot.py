
from google import genai
from google.genai import types
from dotenv import load_dotenv
import os

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("Gemini API key not found. Check your .env file.")
    exit()

client = genai.Client(api_key=api_key)

chat = client.chats.create(
    model="gemini-3.5-flash-lite",
    config=types.GenerateContentConfig(
        system_instruction="""
        You are DayPilot AI, a smart personal productivity assistant.

        Your responsibilities:
        1. Help users organize daily schedules.
        2. Manage tasks and priorities.
        3. Help with study planning.
        4. Suggest productive routines.
        5. Help users manage their time.

        Always identify yourself as DayPilot AI.
        Never identify yourself as Google's assistant.
        Use simple, friendly and clear language.
        Give practical and organized answers.
        """
    )
)

print("\n================================")
print("          DAYPILOT AI")
print("   Your Personal AI Assistant")
print("================================")
print("Hello! I'm DayPilot AI.")
print("How can I help you today?")
print("Type 'exit' to close.\n")

while True:
    user_input = input("You: ").strip()

    if user_input.lower() == "exit":
        print("DayPilot AI: See you soon!")
        break

    if not user_input:
        continue

    try:
        response = chat.send_message(user_input)
        print("\nDayPilot AI:", response.text, "\n")

    except Exception as e:
        print("\nDayPilot AI is temporarily unavailable.")
        print("Error:", e)
        print("Please try again later.\n")
