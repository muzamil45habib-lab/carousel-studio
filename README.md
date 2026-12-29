# Carousel Studio

A local app that turns an idea into ready-to-upload Instagram carousel slides. It runs on your own PC at `127.0.0.1` and works with free API tiers.

## What it does

- Learns an account's carousel style from 5 of its existing carousels
- Writes the slides and caption from an idea you type in the chat
- Finds or makes a picture for each scene: Pexels photos first, then a free Kaggle GPU, then Cloudflare
- Exports the slides as JPG files, with the caption
- Keeps a separate style for each account
- Includes fonts for Latin, Cyrillic, Devanagari, Arabic and Urdu text

## Requirements

- Python 3.10 or newer
- Microsoft Edge, Google Chrome or Chromium (used to render the slides)
- Your own API keys. Gemini, or a local Ollama model, writes the text. Pexels, Kaggle and Cloudflare supply the pictures.

## Run it

```
pip install -r requirements.txt
python app/main.py
```

Then, in the app:

1. Add your keys in **Settings** and press **Save and test**.
2. Add an account, give it 5 carousels and press **Learn style**.
3. Send an idea in the chat. If the sample looks right, press **Approve style**.
4. Press **Export**. The files are saved in `accounts/<account>/output`.

## Your keys and data

Keys are saved in `settings/`, and carousels in `accounts/`. Git ignores both folders. Never share them.

## Status

Early version, developed on Windows. Bug reports and pull requests are welcome.

## License

The code is under the [MIT License](LICENSE). The bundled fonts keep their own licenses, in `app/fonts/licenses`.
