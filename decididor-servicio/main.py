# --- Importaciones necesarias ---
import functions_framework  # Framework para definir funciones en Cloud Functions
import json  # Para manejar datos en formato JSON
import os  # Para acceder a variables de entorno
import requests  # Para realizar solicitudes HTTP
import vertexai  # Cliente de Vertex AI
from vertexai.preview.generative_models import GenerativeModel  # Modelo generativo de Vertex AI
import google.auth.transport.requests  # Transporte seguro para autenticación
import google.oauth2.id_token  # Para obtener ID tokens
from urllib.parse import unquote  # Para decodificar URLs
import re  # Para trabajar con expresiones regulares
# --- Configuración ---
# URL de tus Cloud Functions
SPEECH_TO_TEXT_FUNCTION_URL = "https://speech-to-text-gcc-1009544784389.europe-west1.run.app"
CONCRETE_ORDER_PROCESSING_FUNCTION_URL = "https://classicedit-1009544784389.europe-west1.run.app"
GENERATIVE_AI_FUNCTION_URL = "https://generar-vertex-1009544784389.europe-west1.run.app"


def url_to_gs_path(url: str) -> str:
    """
    Convierte una URL pública de Google Cloud Storage en una ruta gs://bucket/object

    Args:
        url (str): URL pública del archivo en Google Cloud Storage.

    Returns:
        str: Ruta en formato gs://bucket/object
             o None si la URL no es válida.
    """
    if url.startswith("gs://"):
        #Si la url ya tiene el formato requerido la devuelve tal cual.
        return url
    
    if url.startswith("http"):
        match = re.search(r'/b/([^/]+)/o/([^?]+)', url)
        if match:
            bucket = match.group(1)
            obj_encoded = match.group(2)
            obj = unquote(obj_encoded)
            return f"gs://{bucket}/{obj}"
    
    return None




def authenticated_post(url, json_data):
    """
    Realiza una solicitud POST autenticada con ID Token a una URL protegida por IAM (Cloud Run o Cloud Functions).

    Args:
        url (str): URL del servicio protegido (también usado como audience).
        json_data (dict): Payload JSON que se enviará como body.

    Returns:
        str: Contenido de la respuesta como string.

    Raises:
        requests.RequestException: En caso de error de red o autenticación.
    """

    # Obtener ID token de autenticación
    auth_req = google.auth.transport.requests.Request()
    id_token = google.oauth2.id_token.fetch_id_token(auth_req, url)

    # Encabezados
    headers = {
        "Authorization": f"Bearer {id_token}",
        "Content-Type": "application/json"
    }

    # Enviar la solicitud POST
    response = requests.post(url, headers=headers, json=json_data)

    # Lanza excepción si la respuesta tiene error
    response.raise_for_status()
    if response != None:
        return response


# --- Definición de órdenes concretas con sus propiedades, Estas ordenes seran las que se envien a la cloud function ClassicEdit---
ORDENES_CONCRETAS_DEF = {
    "bajar brillo": {"command_key": "BAJAR_BRILLO", "expects_value": True, "unit": "%"},
    "subir brillo": {"command_key": "SUBIR_BRILLO", "expects_value": True, "unit": "%"},
    "bajar contraste": {"command_key": "BAJAR_CONTRASTE", "expects_value": True, "unit": "%"},
    "subir contraste": {"command_key": "SUBIR_CONTRASTE", "expects_value": True, "unit": "%"},
    "cambiar a blanco y negro": {"command_key": "BLANCO_Y_NEGRO", "expects_value": False},
    "poner en blanco y negro": {"command_key": "BLANCO_Y_NEGRO", "expects_value": False},
    "invertir colores": {"command_key": "INVERTIR_COLORES", "expects_value": False},
    "rotar imagen": {"command_key": "ROTAR_IMAGEN", "expects_value": True, "unit": "grados"},
    "bajar saturacion": {"command_key": "BAJAR_SATURACION", "expects_value": True, "unit": "%"},
    "subir saturacion": {"command_key": "SUBIR_SATURACION", "expects_value": True, "unit": "%"},
}
# --- Inicialización de Vertex AI ---
PROJECT_ID = os.environ.get("GCP_PROJECT") # ID del proyecto GCP
GEMINI_REGION = "europe-west1" # Región de Gemini
vertexai.init(project=PROJECT_ID, location=GEMINI_REGION)

gemini_model = GenerativeModel("gemini-2.0-flash") # Carga el modelo generativo Gemini 2.0 Flash

@functions_framework.http
def process_request(request):
    """
    Cloud Function que recibe peticiones POST con un JSON desde el Front End,
    detecta si se ha pasado audio o texto, si se ha pasado audio lo pasa a text con Speech-to-Text,
    luego llama a Gemini para adaptar los datos de entrada a las funciones de edicion y decidir a cual funcion se llamara en función del texto o audio de entrada
    y si todo sale bien devuelve un codigo 200.
    """
    #Comprueba si el metodo de llamada es post
    if request.method != 'POST':
        return 'Method Not Allowed', 405

    try:
        request_json = request.get_json(silent=True)
        if not request_json:
            raise ValueError("Invalid JSON in request body.")

        # --- Extracción de datos del cuerpo de la solicitud ---
        print("Datos:", request_json)
        request_id = request_json.get("requestId")
        image_ref_original = url_to_gs_path(request_json.get("imageRef")) #Adaptamos enlace al formato especificado
        audio_ref = url_to_gs_path(request_json.get("audioRef"))
        text = request_json.get("text")  # Texto puede venir directamente o transcribirse

        if not request_id:
            return 'Missing "requestId" in request body', 400
        if not image_ref_original:
            return 'Missing "imageRef" in request body', 400

         # --- Si hay audio, usar función Speech-to-Text ---
        if audio_ref and audio_ref.startswith("gs://"):
            print(f"audioRef presente: {audio_ref}. Llamando a la función de Speech-to-Text...")
            try:
                stt_response = authenticated_post(SPEECH_TO_TEXT_FUNCTION_URL, {"audio_file": audio_ref})

                stt_result = stt_response.json()

                # Verificar si la respuesta contiene el texto transcrito
                if "transcript" in stt_result:
                    text = stt_result["transcript"]
                    print(f"Texto transcrito: '{text}'")
                else:
                    print("La función de Speech-to-Text no devolvió un 'transcript'.")

            except requests.exceptions.RequestException as e:
                print(f"Error al llamar a la función de Speech-to-Text: {e}")


        if text:
            # Usar Gemini para clasificar la intención
            print(f"Clasificando intención con Gemini para el texto: '{text}'")

            # Construir el prompt para Gemini
            concrete_orders_list = ", ".join([f"'{k}'" for k in ORDENES_CONCRETAS_DEF.keys()])
            prompt = f"""
            Eres un asistente que clasifica comandos para procesamiento de imágenes.
            Dada la siguiente entrada del usuario, determina si se trata de una "orden_concreta" o si requiere "ia_generativa".

            Las "ordenes_concretas" que puedes reconocer son: {concrete_orders_list}.
            Para las órdenes que esperan un valor (como brillo o contraste), extrae el número y su unidad (si está presente). Por ejemplo, "baja el brillo un 20%".

            Tu respuesta debe ser un objeto JSON limpio con el siguiente formato:
            {{
            "tipo_accion": "orden_concreta" | "ia_generativa",
            "orden": "NOMBRE_DE_LA_ORDEN" (si es concreta),
            "valor": "VALOR_NUMERICO" (si aplica y se extrae),
            "unidad": "UNIDAD" (ej. "%", "grados", si aplica),
            "prompt_para_ia": "Prompt para editar la imagen con Vertex AI" (si es ia_generativa),
            "razon": "Explicación de la decisión (opcional)"
            }}

            Si es una "orden_concreta" que no espera un valor (ej. "blanco y negro"), omite los campos "valor" y "unidad".
            Si no se ajusta a ninguna "orden_concreta" o es una petición más compleja/creativa, clasifícala como "ia_generativa".

            Entrada del usuario: "{text}"
            Devuelve solo el objeto JSON, sin envolverlo en bloques de código ni comillas. No uses json ni .
            """
            
            try:
                # Realizar la inferencia con Gemini
                generation_config = {
                    "max_output_tokens": 200,
                    "temperature": 0.1, 
                    "top_p": 0.8,
                    "top_k": 40
                }
                
                response_gemini = gemini_model.generate_content(
                    contents=[prompt],
                    generation_config=generation_config
                )

                # Limpieza del resultado si viene con formato de código
                gemini_output_text = response_gemini.text
                if gemini_output_text.startswith("```json"):
                    gemini_output_text = gemini_output_text[7:]  # elimina ```json
                if gemini_output_text.endswith("```"):
                    gemini_output_text = gemini_output_text[:-3]
                print(f"Respuesta de Gemini:\n{gemini_output_text}")

                # Intentar parsear el JSON de la respuesta de Gemini
                classification_result = json.loads(gemini_output_text)
                #Decidir la funcion a la cual llamar
                action_type = classification_result.get("tipo_accion")


                # --- Procesar orden concreta ---
                if action_type == "orden_concreta":
                    order_name = classification_result.get("orden")
                    order_value = classification_result.get("valor")
                    order_unit = classification_result.get("unidad")

                    # Preparar el payload para la función de órdenes concretas
                    concrete_payload = {
                        "orden": order_name,
                        "valor": order_value,
                        "unidad": order_unit,
                        "imageRef": image_ref_original,
                        "requestId": request_id, 
                        "original_text": text 
                    }

                    print(f"Enviando a la función de órdenes concretas: {concrete_payload}")
                    #Llamada a la cloud function de Classic Edit
                    try:
                        authenticated_post(CONCRETE_ORDER_PROCESSING_FUNCTION_URL, concrete_payload)
                        print(f"Petición de orden concreta ({order_name}) enviada exitosamente.")
                    except Exception as e:
                        print(f"Error al llamar a la función de órdenes concretas: {e}")
                # --- Procesar petición con IA generativa ---
                elif action_type == "ia_generativa":
                    prompt_for_ai = classification_result.get("prompt_para_ia")
                    print(f"Enviando a la función de IA Generativa: '{prompt_for_ai}'")
                    try:
                        # Preparar el payload para la función de vertex ai
                        concrete_payload = {
                            "requestId": request_id,
                            "imageRef": image_ref_original,
                            "prompt_for_ai": prompt_for_ai,
                            "original_text": text
                        }
                        #Llamada a la cloud function de IA generativa
                        authenticated_post(GENERATIVE_AI_FUNCTION_URL, concrete_payload)
                    except Exception as e:
                        print(f"Error al llamar a la función de IA Generativa: {e}")

                else:
                    print(f"Tipo de acción desconocido de Gemini: {action_type}. Loggeando y devolviendo respuesta básica.")

            except json.JSONDecodeError as e:
                print(f"Error al parsear la respuesta JSON de Gemini: {e}. Respuesta cruda: {gemini_output_text}")

            except Exception as e:
                print(f"Error general al interactuar con Gemini o procesar su respuesta: {e}")
        #Retornar 200 ok si todo a ido bien
        return '', 200
    # --- Manejo de errores ---
    except ValueError as e:
        return f'Bad Request: {e}', 400
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        return f'Internal Server Error: {e}', 500