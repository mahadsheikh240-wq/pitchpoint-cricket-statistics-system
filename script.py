import requests

url = "https://www.cricmetric.com/index.py"

response = requests.get(url)

print("Status Code:", response.status_code)

print("\nFirst 5000 characters:\n")
print(response.text[:5000])