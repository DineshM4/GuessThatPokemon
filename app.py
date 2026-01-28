from flask import Flask, render_template, request, redirect, url_for, session
import pandas as pd
import numpy as np
import requests
from PIL import Image
from io import BytesIO
import os

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")

# ---------------- DATA LOADING ---------------- #
pokemon_df = pd.read_csv("pokemonList.csv")
pokemon_df = pokemon_df.drop(
    columns=['Total', "ID", 'HP', "Attack", "Defense",
             "Sp. Atk", 'Sp. Def', "Speed", 'Type2']
)
pokemon_df['Special Form'] = pokemon_df['Special Form'].replace({" ": None})

# ---------------- HELPER METHODS ---------------- #


def GetGuessingPokemon(df):
    rng = np.random.default_rng()
    return df.iloc[rng.integers(0, len(df))]


def normalize_name(name):
    return name.lower().replace(" ", "-").replace("'", "").replace(".", "")


def GetStageEvolution(pokemon_name):
    stage = 1
    while True:
        url = f"https://pokeapi.co/api/v2/pokemon-species/{pokemon_name}"
        response = requests.get(url, timeout=5)
        if response.status_code != 200:
            return None
        data = response.json()
        if data["evolves_from_species"] is None:
            return stage
        pokemon_name = data["evolves_from_species"]["name"]
        stage += 1


def PrimaryColor(pokemon_name):
    url = f"https://pokeapi.co/api/v2/pokemon-species/{pokemon_name}"
    response = requests.get(url, timeout=5)
    if response.status_code == 200:
        return response.json()["color"]["name"]
    else:
        return None


def GetImage(name):
    try:
        url = f"https://pokeapi.co/api/v2/pokemon/{name}"
        response = requests.get(url, timeout=5)
        response.raise_for_status()  # raises HTTPError for bad status
        sprite_url = response.json(
        )["sprites"]["other"]["official-artwork"]["front_default"]
        if not sprite_url:
            return None  # no sprite available
        return SilhouetteImg(sprite_url)
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"Error fetching image for {name}: {e}")
        return None


def SilhouetteImg(img_url):
    try:
        response = requests.get(img_url, timeout=5)
        response.raise_for_status()
        img = Image.open(BytesIO(response.content)).convert("RGBA")
        arr = np.array(img)
        arr[:, :, :3] = 0  # set RGB to black
        return Image.fromarray(arr)
    except (requests.RequestException, OSError, ValueError) as e:
        print(f"Error creating silhouette from {img_url}: {e}")
        return None


# ---------------- ROUTES ---------------- #


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/home")
def home():
    return render_template("index.html")


@app.route("/start")
def start():
    pokemon = GetGuessingPokemon(pokemon_df)
    source = request.args.get("source")
    temp = 0
    temp2 = 0
    if source == "stats":
        temp = session["wins"]
        temp2 = session["games"]
    session.clear()
    session.update({
        "pokemon_name": pokemon["Name"],
        "normalized": normalize_name(pokemon["Name"]),
        "guesses_left": 10,
        "guessed": [],
        "hints": {},
        "wins": session.get("wins", temp),
        "games": session.get("games", temp2)
    })
    return redirect(url_for("game"))


@app.route("/game", methods=["GET", "POST"])
def game():
    if request.method == "POST":
        if "skip" in request.form:
            session["games"] += 1
            return redirect(url_for("result", win=0))

        guess = request.form["guess"].title()
        correct = session["pokemon_name"]

        if guess == correct:
            session["wins"] += 1
            session["games"] += 1
            return redirect(url_for("result", win=1))

        if guess in session["guessed"]:
            return redirect(url_for("game"))

        if guess in pokemon_df["Name"].values:
            session["guessed"].append(guess)
            session["guesses_left"] -= 1
        else:
            return redirect(url_for("game"))

    # HINT RELEASE SYSTEM
    g = session["guesses_left"]
    name = session["normalized"]
    row = pokemon_df[pokemon_df["Name"] == session["pokemon_name"]].iloc[0]
    hints = session["hints"]

    if g == 10:
        hints["Generation"] = int(row["Generation"])
    if g == 8:
        stage = GetStageEvolution(name)
        hints["Stage"] = ["Basic", "Stage 1", "Stage 2"][stage - 1]
    if g == 6:
        hints["Has Special Form"] = "Yes" if row["Special Form"] else "No"
    if g == 5 and row["Special Form"]:
        hints["Form Name"] = row["Special Form"].replace(
            row["Name"], "").strip()
    if g == 4:
        hints["Primary Color"] = PrimaryColor(name)
    if g == 2:
        hints["Primary Type"] = row["Type1"]
    if g == 1:
        img = GetImage(name)
        if img:
            path = f"static/silhouettes/{name}.png"
            os.makedirs("static/silhouettes", exist_ok=True)
            try:
                img.save(path)
                hints["Silhouette Image"] = path
            except OSError as e:
                print(f"Error saving image {path}: {e}")
                hints["Silhouette Image"] = None
        else:
            hints["Silhouette Image"] = None

    session["hints"] = hints

    if g <= 0:
        session["games"] += 1
        return redirect(url_for("result", win=0))

    return render_template("game.html",
                           guesses=session["guessed"],
                           hints=hints,
                           guesses_left=g)


@app.route("/result")
def result():
    return render_template("result.html",
                           win=request.args.get("win") == "1",
                           answer=session["pokemon_name"], wins=session["wins"],
                           games=session["games"], source="stats")
