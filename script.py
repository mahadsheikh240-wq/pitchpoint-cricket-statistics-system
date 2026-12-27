
import requests

url = (
    "https://www.cricmetric.com/jscripts/playerstatsdata.py"
    "?role=batsman&format=ODI&groupby=year&player=V+Kohli"
    "&start_date=1877-01-01&end_date=2026-12-27"
    "&start_over=0&end_over=9999&max_innings=1000"
    "&sig=b722ce06d6d4f0e11ead5a3095f80c10e9ac01fecef9c74e0310f1dc0901a18d"
)

response = requests.get(url)

print("Status:", response.status_code)
print("Content-Type:", response.headers.get("Content-Type"))

data = response.json()

print("API response:", data)

if response.status_code != 200 or "data" not in data:
    print("Statistics could not be retrieved.")
    exit()

print("\n--- RESPONSE KEYS ---")
print(data.keys())

print("\n--- COLUMN HEADERS ---")
print(data["data"]["cols"])

print("\n--- FIRST 5 ROWS ---")
for row in data["data"]["rows"][:5]:
    print(row)

print("\n--- FOOTER ---")
print(data.get("footer"))
