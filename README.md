# Integration Builder (prototype)

Point it at API docs, get a read-only Python connector, test it in a sandbox, then download it.

## Run
    py -m pip install -r requirements.txt
    py app.py            # open http://127.0.0.1:5000
    py test_prototype.py

## Gemini key

Create a `.env` file in this folder (a blank one is included) and add your key:

    GEMINI_API_KEY=your-new-key

You can also set `GEMINI_API_KEY` or `GOOGLE_API_KEY` in the terminal instead of using `.env`.
Without a key, Demo mode still works.

The default model is `gemini-3.5-flash-lite`. Change `MODEL` in `.env` to use another Gemini model.

## Supported demo providers

Calendly, GitHub, OpenWeather, Notion. Select a provider in the web page.

## Flow
docs -> AI writes code -> safety scan -> fake provider sandbox -> (retry up to 2 times) -> human review -> download

## Using the downloaded connector
    INTEGRATION_TOKEN=your_token python connector.py > data.json

The required token/scopes depend on the provider.

## Limits of this prototype
- Demo sandbox mocks are built for the supported providers only. Another app needs its own fake API and tests.
- Docs pages that need JavaScript cannot be read by link; paste the text or OpenAPI file.
- The safety scan and subprocess are not real isolation. Production needs a locked-down container.
- "Usage" is the closest activity metric the API exposes, not logins.
