
import os
import requests
import json
from dotenv import load_dotenv

# Load API keys from .env
load_dotenv()

API_KEYS = [
    os.getenv("CRICKET_API_KEY_1"),
    os.getenv("CRICKET_API_KEY_2"),
    os.getenv("CRICKET_API_KEY_3")
]

API_KEYS = [key for key in API_KEYS if key]

if not API_KEYS:
    raise ValueError("No API keys found in .env file")

# Use the first available key for this test
API_KEY = API_KEYS[0]

url = "https://api.cricketdatabase.com/v1/players/babar-azam/stats"

headers = {
    "Authorization": f"Bearer {API_KEY}"
}

try:
    response = requests.get(
        url,
        headers=headers,
        timeout=30
    )

    print("Status Code:", response.status_code)
    print("Remaining Quota:",
          response.headers.get("X-Quota-Remaining", "Unknown"))

    response.raise_for_status()

    result = response.json()
    data = result["data"]

    print("\nPLAYER:", data["name"])
    print("Data Through:", data.get("data_through"))
    print("Coverage:", data.get("scope"))

    for format_name in ["test", "odi", "t20i"]:
        print(f"\n{'=' * 15} {format_name.upper()} {'=' * 15}")

        batting = data["batting"].get(format_name, {})
        bowling = data["bowling"].get(format_name, {})

        print("\nBATTING:")
        print(json.dumps(batting, indent=4))

        print("\nBOWLING:")
        print(json.dumps(bowling, indent=4))

    print("\nFull statistics retrieved successfully!")

except requests.exceptions.RequestException as error:
    print("\nAPI request failed:", error)

except (KeyError, ValueError) as error:
    print("\nUnexpected response structure:", error)
