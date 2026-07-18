import os


# Unit tests opt into temporary cache directories explicitly.
os.environ["VOICE_AUDIO_CACHE_DIR"] = ""
