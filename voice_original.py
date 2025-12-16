import speech_recognition as sr
import yt_dlp
import vlc
import time
import os
import pandas as pd
from datetime import datetime
from flask import Flask, render_template
from flask_socketio import SocketIO
import threading
import pickle
import tensorflow as tf
from tensorflow.keras.models import load_model
import numpy as np

repeat_mode = False
download = False
current_song_name = None
media = None
excel_file = "song_history1.xlsx"

# Function to recognize speech
def recognize_speech():
    recognizer = sr.Recognizer()
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source)
        socketio.emit("update_sidebar", {"command": "Listening..."})
        print("Listening...")
        while True:
            try:
                audio = recognizer.listen(source, phrase_time_limit=15)
                command = recognizer.recognize_google(audio, language="en-US")
                print("You said:", command)
                socketio.emit("update_sidebar", {"command": command}) #new line
                return command.lower()
            except sr.UnknownValueError:
                continue
            except sr.RequestError:
                print("Speech recognition service is unavailable.")
                return None

# Function to search for a song on YouTube using yt-dlp
def search_youtube(song_name, download=False):
    print(f"Searching YouTube for: {song_name}")
    socketio.emit("update_sidebar", {"command": f"Searching YouTube for: {song_name}"})
    if download:
        os.makedirs("downloads", exist_ok=True)
    ydl_opts = {
        "quiet": True,
        "format": "bestaudio/best",
        "default_search": "ytsearch",
        "noplaylist": True 
    }
    if download:
        os.makedirs("downloads", exist_ok=True)
        ydl_opts["outtmpl"] = os.path.join("downloads", "%(title)s.%(ext)s")
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch:{song_name}", download=download)
        if "entries" in info:
            entry = info["entries"][0]
            video_id = entry["id"]
            #get_recommendations(video_id)
            # for i in range(5):
            #     socketio.emit("update_tracklist", {"song": "baby", "url": "jb"})
            video_url = f"https://www.youtube.com/watch?v={video_id}"
            
            socketio.emit("update_sidebar", {"command": f"Playing: {entry['title']}"})

            return entry["url"], entry["title"], entry.get("artist", "Unknown Artist")
    return None, None, None

def get_recommendations(artist_name):
    print(f"Fetching recommendations for artist: {artist_name}")

    ydl_opts = {
        "quiet": True,
        "extract_flat": True,  # Get metadata only, no download
        "skip_download": True
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        #Search for songs from the same artist
        info = ydl.extract_info(f"ytsearch5:{artist_name} songs", download=False)

        if "entries" in info and len(info["entries"]) > 0:
            recommendations = info["entries"][:2]  # Get the first 5 results
        else:
            print("No artist-based recommendations found.")
            return

        for rec in recommendations:
            rec_title = rec.get("title", "Unknown Title")
            rec_url = f'https://www.youtube.com/watch?v={rec["id"]}'
            print(f"Recommended: {rec_title} ({rec_url})")
            socketio.emit("update_tracklist", {"song": rec_title, "url": rec_url})

# Function to play a YouTube song using VLC
def play_youtube_song(video_url):
    print(f"Playing song: {video_url}")
    player = vlc.MediaPlayer(video_url)
    player.play()
    return player

# Function to log song history to an Excel file
def log_song_excel(song_title, artist, user_name="Alice"):
    if " - " in song_title:
        artist, song_title = song_title.split(" - ", 1)
    new_entry = {
        "Song": song_title.strip(),
        "Artist": artist.strip(),
        "User": user_name
    }
    song_name = song_title.strip()
    artist_name = artist.strip()
    if artist_name == "Unknown Artist":
        get_recommendations(song_name)
    else:
        get_recommendations(artist_name)
    socketio.emit("update_player", {"title": song_title.strip(), "artist": artist.strip()})
    try:
        existing_df = pd.read_excel(excel_file)
        if not all(col in existing_df.columns for col in ["Song", "Artist", "User"]):
            raise ValueError("Excel file is missing required columns.")
        df = pd.concat([existing_df, pd.DataFrame([new_entry])], ignore_index=True)
    except (FileNotFoundError, ValueError):
        df = pd.DataFrame([new_entry], columns=["Song", "Artist", "User"])
    df.to_excel(excel_file, index=False)

def update_progress():
    while True:
        if media and media.is_playing():
            duration = media.get_length() / 1000  # Convert to seconds
            current_time = media.get_time() / 1000  # Convert to seconds
            socketio.emit("update_progress", {"current": current_time, "duration": duration})
            # Restart the song if repeat mode is on and the song ends
            if repeat_mode and current_time >= duration - 1:
                media.set_time(0)  # Restart the song from the beginning

        time.sleep(1)

# progress_thread = threading.Thread(target=update_progress, daemon=True)
# progress_thread.start()


app = Flask(__name__)
socketio = SocketIO(app)

@app.route('/')
def index():
    return render_template('voice2.html')

def start_flask():
    socketio.run(app, debug=True, use_reloader=False)

flask_thread = threading.Thread(target=start_flask, daemon=True)
flask_thread.start()

@socketio.on("pause_resume")
def handle_pause_resume(data):
    global media
    if media:
        if data["state"] == "pause":
            media.pause()
            socketio.emit("update_play_state", {"state": "pause"})
        elif data["state"] == "resume":
            media.play()
            socketio.emit("update_play_state", {"state": "play"})

@socketio.on("toggle_repeat")
def handle_toggle_repeat(data):
    global repeat_mode
    repeat_mode = data["state"] == "ON"
    print(f"Repeat Mode: {'ON' if repeat_mode else 'OFF'}")
    socketio.emit("update_repeat_state", {"state": "ON" if repeat_mode else "OFF"})


# Main loop for voice commands
while True:
    command = recognize_speech()
    if command is None:
        continue

    if command == "stop" and 'media' in locals():
        print("Stopping music")
        socketio.emit("update_sidebar", {"command": "Stopping music"})
        socketio.emit("update_play_state", {"state": "stop"})
        media.stop()

    elif "bye" == command or "bye-bye" == command or "bye bye" == command:
        print("Exiting.")
        socketio.emit("close_ui")  # Notify the UI to close
        time.sleep(2)  # Give time for the UI to receive the event
        break

    elif "next" == command:
        print("Loading Next Song")
        socketio.emit("update_sidebar", {"command": "Loading Next Song"})

    elif "pause" in command and 'media' in locals():
        socketio.emit("update_sidebar", {"command": "Pausing music"})
        print("Pausing music...")
        socketio.emit("update_play_state", {"state": "pause"})
        media.pause()

    elif "resume" in command and 'media' in locals():
        socketio.emit("update_sidebar", {"command": "Resuming music"})
        print("Resuming music...")
        socketio.emit("update_play_state", {"state": "play"})
        media.play()

    elif "repeat on" in command and not repeat_mode:
        repeat_mode = True
        print("Repeat mode: ON")
        socketio.emit("update_repeat_state", {"state": "ON"})

    elif "repeat off" in command and repeat_mode:
        repeat_mode = False
        print("Repeat mode: OFF")
        socketio.emit("update_repeat_state", {"state": "OFF"})

    elif "download" in command:
        if current_song_name:
            socketio.emit("update_sidebar", {"command": f"Downloading '{current_song_name}'..."})
            print(f"Downloading '{current_song_name}'...")
            search_youtube(current_song_name, download=True)
            socketio.emit("update_sidebar", {"command": "Download complete."})
            print("Download complete.")
        else:
            print("No song to download.")

    elif "play" in command or ("play" in command and 'media' in locals()):
        socketio.emit("update_play_state", {"state": "play"})
        if media:
            socketio.emit("update_play_state", {"state": "stop"})
            media.stop()
        song_name = command.replace("play", "").strip()
        if not song_name:
            socketio.emit("update_sidebar", {"command": "Song not detected."})
            print("Song not detected.")
            continue
        current_song_name = song_name
        video_url, song_title, artist = search_youtube(song_name, download=False)
        if video_url:
            media = play_youtube_song(video_url)
            time.sleep(2)
            log_song_excel(song_title, artist)  # Log song history
            
        # Restart progress tracking for the new song
        threading.Thread(target=update_progress, daemon=True).start()
