import requests

url = "https://ogladajanime.pl/anime/mushoku-tensei-iii-isekai-ittara-honki-dasu/1"
headers = {"User-Agent": "Mozilla/5.0"}
resp = requests.get(url, headers=headers)
print("Status:", resp.status_code)
with open("oa_episode.html", "w") as f:
    f.write(resp.text)
