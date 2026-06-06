import requests
from bs4 import BeautifulSoup

# URL to scrape
url = "https://exam.sanand.workers.dev/tds-2025-01-ga2"

# Fetch the page content
response = requests.get(url)

# Check if request was successful
if response.status_code == 200:
    soup = BeautifulSoup(response.text, "html.parser")

    # Extract all links
    links = [a["href"] for a in soup.find_all("a", href=True)]
    
    # Extract all text content
    text_content = soup.get_text()

    # Print results
    print("Extracted Links:")
    print("\n".join(links))

    print("\nExtracted Content:")
    print(text_content[:1000])  # Print first 1000 characters for preview
else:
    print(f"Failed to fetch the page. Status code: {response.status_code}")