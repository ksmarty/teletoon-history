#!/usr/bin/env python3
"""Tag every record with what the show is *about* — content themes, not slots.

  python3 scripts/tag_themes.py

Writes data/themes.json: {"by_id": {id: [theme, ...]}, "counts": {theme: n}}.

Themes answer the question "find me the Christmas ones" / "the ones with
animals", which the slot tags (morning, weekend, holiday) cannot: those say
*when* a title aired, this says *what it is*. Two signals are combined:

  1. title keywords, matched on word boundaries across the English title, the
     log variants, the French title and the Wikipedia article name;
  2. genre statements pulled from Wikidata (anime, superhero, science fiction…),
     which catch titles whose names say nothing.

Rules are deliberately narrow. A theme is only worth a filter chip if clicking
it finds the thing you pictured, so "cat" is matched as a word (and never
inside "catalogue"), and generic words like "love" or "adventure" are left out.
"""
import json
import re
import unicodedata

TITLES = "data/titles.json"
WIKI = "data/wiki.json"
OUT = "data/themes.json"

LABELS = {
    "christmas": "Christmas",
    "halloween": "Halloween",
    "easter": "Easter",
    "valentines": "Valentine's",
    "summer": "Summer",
    "school": "School",
    "sports": "Sports",
    "music": "Music",
    "space": "Space & robots",
    "fantasy": "Fantasy & magic",
    "animals": "Animals",
    "superhero": "Superheroes",
    "pirates": "Pirates & ninjas",
    "food": "Food",
    "mystery": "Mystery & spies",
    "horror": "Spooky & monsters",
    "anime": "Anime",
    "western": "Westerns",
    "toys": "Toys & games",
    "fairytale": "Fairy tales",
}

# word-boundary keyword rules; each theme's list is OR-ed together
RULES = {
    "christmas": [
        r"\bchristmas\b", r"\bxmas\b", r"\bnoel\b", r"\bsanta\b", r"\brudolph\b",
        r"\bnutcracker\b", r"\bsnowman\b", r"\breindeer\b", r"\bmistletoe\b",
        r"\bhanukkah\b", r"\bkwanzaa\b", r"\bgingerbread\b", r"\bscrooge\b",
    ],
    "halloween": [
        r"\bhalloween\b", r"\bhowl-oween\b", r"\boween\b", r"\bspooky\b",
        r"\bspooktacular\b", r"\bhaunted\b", r"\bgoblins?\b", r"\bpumpkin\b",
        r"\bcandy corn\b", r"\btrick or treat\b", r"\bboo!\b",
    ],
    "easter": [r"\beaster\b", r"\bp[aâ]ques\b", r"\beaster bunny\b"],
    "valentines": [r"\bvalentines?\b", r"\bvalentine'?s day\b", r"\bcupid\b"],
    "summer": [r"\bsummer\b", r"\bbeach\b", r"\bvacation\b", r"\bsummer camp\b", r"\bsurf\b"],
    "school": [r"\bschool\b", r"\bclassroom\b", r"\bhomework\b", r"\bteacher\b", r"\bhigh school\b"],
    "sports": [
        r"\bhockey\b", r"\bsoccer\b", r"\bfootball\b", r"\bbaseball\b", r"\bbasketball\b",
        r"\bskate\b", r"\bsnowboard\b", r"\bolympic", r"\bwrestl", r"\bboxing\b",
        r"\bkarate\b", r"\brac(e|es|ing)\b", r"\bracers?\b", r"\bmotocross\b",
        r"\bgolf\b", r"\btennis\b", r"\bderby\b", r"\bchampionship\b", r"\bcoach\b",
        r"\btournament\b", r"\bskating\b", r"\bgoalie\b", r"\bquarterback\b",
    ],
    "music": [
        r"\bmusic\b", r"\b(music )?band\b", r"\brock\b", r"\bhoser\b", r"\bsing(er|ing)?\b",
        r"\bsongs?\b", r"\bconcert\b", r"\bmusical\b", r"\bdanc(e|ing)\b", r"\bchoir\b",
        r"\borchestra\b", r"\bjukebox\b", r"\bhip hop\b", r"\brap\b",
    ],
    "space": [
        r"\bspace\b", r"\bastronaut", r"\brocket\b", r"\bplanet\b", r"\bgalaxy\b",
        r"\baliens?\b", r"\brobots?\b", r"\bandroids?\b", r"\bcyborg\b",
        r"\binvent(or|ion)", r"\bscience\b", r"\blaboratory\b", r"\bexperiment\b",
    ],
    "fantasy": [
        r"\bmagic(al)?\b", r"\bwizard", r"\bwitch(es)?\b", r"\bfairy\b", r"\bdragons?\b",
        r"\bcastle\b", r"\bknights?\b", r"\bprincess", r"\bunicorn", r"\bmyths?\b",
        r"\blegends?\b", r"\bgenie\b", r"\btrolls?\b", r"\belves\b", r"\bkingdom\b",
        r"\bsword", r"\bspell\b", r"\benchanted\b", r"\bfairies\b",
    ],
    "animals": [
        r"\bdogs?\b", r"\bpupp(y|ies)\b", r"\bcats?\b", r"\bkittens?\b", r"\bhorses?\b",
        r"\bbears?\b", r"\bbunn(y|ies)\b", r"\banimals?\b", r"\bzoo\b", r"\bfarm\b",
        r"\bdinosaur", r"\bmonkeys?\b", r"\belephants?\b", r"\bpets?\b", r"\bmice\b",
        r"\brats?\b", r"\bfrogs?\b", r"\bducks?\b", r"\bpenguins?\b", r"\bturtles?\b",
        r"\blions?\b", r"\btigers?\b", r"\bbeavers?\b", r"\bsquirrel",
    ],
    "superhero": [
        r"\bsuperhero(es)?\b", r"\bspider[- ]?man\b", r"\bbatman\b", r"\bsuperman\b",
        r"\bx[- ]?men\b", r"\bavengers\b", r"\bpower rangers\b", r"\bincredible hulk\b",
        r"\bjustice league\b", r"\bteen titans\b", r"\bfantastic four\b",
    ],
    "pirates": [r"\bpirates?\b", r"\btreasure\b", r"\bninjas?\b", r"\bsamurai\b", r"\bcaptain hook\b"],
    "food": [
        r"\bcook(ing|s)?\b", r"\bchefs?\b", r"\bkitchen\b", r"\bpizza\b", r"\bcandy\b",
        r"\bchocolate\b", r"\bbaker(y)?\b", r"\bcakes?\b", r"\bcereal\b", r"\brestaurant\b",
    ],
    "mystery": [
        r"\bmystery\b", r"\bdetectives?\b", r"\binspector\b", r"\bspy\b", r"\bspies\b",
        r"\bsecret agent\b", r"\bsleuth", r"\bclue", r"\bscooby\b", r"\bsherlock\b",
        r"\bcrime\b", r"\bcase files?\b",
    ],
    "horror": [r"\bhorror\b", r"\bscary\b", r"\bcreepy\b", r"\bnightmares?\b", r"\bghosts?\b", r"\bzombies?\b", r"\bvampires?\b", r"\bwerewol", r"\bmumm(y|ies)\b", r"\bfrankenstein\b", r"\bdracula\b", r"\bmonsters?\b"],
    "anime": [r"\banime\b", r"\bsailor moon\b", r"\bdragon ball\b", r"\bpokemon\b", r"\byu[- ]?gi[- ]?oh\b", r"\bdigimon\b", r"\bbeyblade\b", r"\binuyasha\b", r"\bnaruto\b"],
    "western": [r"\bwestern\b", r"\bcowboy", r"\branch\b", r"\bwild west\b"],
    "toys": [r"\btoys?\b", r"\blego\b", r"\bvideo ?games?\b", r"\bboard ?games?\b", r"\baction figures?\b", r"\bbarbie\b", r"\btransformers\b", r"\bmy little pony\b", r"\bcare bears\b"],
    "fairytale": [r"\bfairy ?tales?\b", r"\bfolk ?tales?\b", r"\bnursery rhymes?\b", r"\bbedtime stories\b", r"\bmother goose\b", r"\bgrimm\b", r"\bcinderella\b", r"\bsnow white\b", r"\bpinocchio\b"],
}

GENRE_RULES = [
    ("anime", re.compile(r"\banime\b|\bmanga\b")),
    ("superhero", re.compile(r"superhero")),
    ("space", re.compile(r"science fiction|sci-?fi|space western")),
    ("fantasy", re.compile(r"\bfantasy\b|magic(al realism)?")),
    ("horror", re.compile(r"\bhorror\b")),
    ("music", re.compile(r"\bmusical\b")),
    ("sports", re.compile(r"\bsport")),
    ("mystery", re.compile(r"\bcrime\b|\bmystery\b|\bdetective\b")),
    ("fairytale", re.compile(r"fairy tale|\bfolklore\b")),
]

COMPILED = {k: re.compile("|".join(v)) for k, v in RULES.items()}
ORDER = list(LABELS)


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip().lower()


def main():
    titles = json.load(open(TITLES))
    wiki = json.load(open(WIKI))
    by_id, counts = {}, {k: 0 for k in LABELS}
    for t in titles:
        w = wiki.get(t["id"]) or {}
        hay = norm(" | ".join([t["title"], *(t.get("variants") or []), w.get("fr") or ""]))
        genres = norm(" ; ".join(w.get("genre") or []))
        hits = [k for k in ORDER if COMPILED[k].search(hay)]
        hits += [k for k, rx in GENRE_RULES if rx.search(genres) and k not in hits]
        # a record tagged everything is a record nobody filters on
        hits = hits[:4]
        if hits:
            by_id[t["id"]] = hits
            for h in hits:
                counts[h] += 1
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"by_id": by_id, "counts": counts, "labels": LABELS}, fh, ensure_ascii=False, indent=0)

    print(f"{len(by_id)} of {len(titles)} records themed")
    for k in sorted(counts, key=lambda x: -counts[x]):
        if counts[k]:
            print(f"  {LABELS[k]:<18} {counts[k]:>4}")

    # spot-check: the biggest titles per theme prove a rule is not matching noise
    air = {t["id"]: t["airings"] for t in titles}
    for k in ("christmas", "halloween", "easter", "animals", "music", "space", "mystery"):
        top = sorted((i for i, th in by_id.items() if k in th), key=lambda i: -air[i])[:5]
        print(f"{k:>10}: " + ", ".join(f"{next(t['title'] for t in titles if t['id'] == i)} ({air[i]})" for i in top))


if __name__ == "__main__":
    main()
