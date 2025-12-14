import functions_framework
from google.cloud import speech
import json

@functions_framework.http
def transcribe_audio_from_gcs(request):
    """
    Cloud Function que recibe una URI de GCS con un archivo de audio,
    realiza Speech-to-Text y devuelve el texto transcrito.
    """
    if request.method != 'POST':
        return 'Method Not Allowed', 405

    try:
        request_json = request.get_json(silent=True)
        if not request_json or "audio_file" not in request_json:
            raise ValueError("Invalid JSON: 'audio_file' key missing.")
        print(request_json)
        audio_gcs_uri = request_json["audio_file"]

        if not audio_gcs_uri.startswith("gs://"):
            return 'Bad Request: "audio_file" must be a Google Cloud Storage URI (gs://...)', 400
        client = speech.SpeechClient()
        audio = speech.RecognitionAudio(uri=audio_gcs_uri)

        config = speech.RecognitionConfig(
            language_code="es-ES",  
            alternative_language_codes=["en-US", "ca-ES", "fr-FR", "de-DE", "it-IT"],  # Idiomas alternativos
            enable_automatic_punctuation=True,
        )

        response = client.recognize(config=config, audio=audio)

        print(f"Iniciada operación de STT para: {audio_gcs_uri}")

        transcribed_text = ""
        if response.results:
            for result in response.results:
                if result.alternatives:
                    transcribed_text += result.alternatives[0].transcript + " "

        transcribed_text = transcribed_text.strip()
        print(f"Texto transcrito de {audio_gcs_uri}: '{transcribed_text}'")
        return json.dumps({"transcript": transcribed_text}), 200, {'Content-Type': 'application/json'}

    except ValueError as e:
        return f'Bad Request: {e}', 400
    except Exception as e:
        print(f"Error en la función de STT: {e}")
        return f'Internal Server Error: {e}', 500