from google.cloud import storage    # Para acceder al storage de google
import vertexai # Cliente de vertex AI
import google.genai  as genai   # Cliente para llamar a la IA generativa 
from google.genai import types  # Extraer la imagen generada 
import functions_framework  
import os

PROJECT_ID = os.environ.get("GCP_PROJECT") #Obtener el Id del proyecto desde las variables de entorno
GEMINI_REGION = "europe-west1" #Región del proyecto para el uso de vertexai
BUCKET_NAME = "phantomedit-images" #nombre del bucket para el storage de las imagenes

#Inicialización del cliente de Google Cloud Storage y Vertex AI
storage_client = storage.Client() 
vertexai.init(project=PROJECT_ID, location=GEMINI_REGION)
genai_client = genai.Client(
    vertexai=True,
    project=PROJECT_ID,
    location="global",
)

#Punto de entrada principal
@functions_framework.http
def generate_image(request):
    """Función que genera imagen y la sube a GCS"""
    print("Funció en procés")
    try:
       #Intenta leer y parsear el JSON de la petición
        request_json = request.get_json(silent=True)
        required_fields = ["requestId", "imageRef", "original_text"]
        
        #Verificar que los campos necesarios para la edición existan en la petición
        if not request_json or not all(field in request_json for field in required_fields):
            return ('Missing required fields (requestId, imageRef, original_text)', 400)

        #Extraer los valores de cada campo
        request_id = request_json["requestId"]
        original_image_ref = request_json["imageRef"]
        prompt = request_json["original_text"]

        # Descargar la imagen original (solo tenemos referencia) del bucket de gcs
        base_image_bytes, original_extension = download_image_from_gcs(original_image_ref)

        # Generar la imagen editada usando VertexAI
        generated_image = generate_image_with_ai(prompt, original_image_ref, original_extension)

        # Subir la imagen editada a GCS y obtener su referencia
        generated_image_url = upload_to_gcs(
            image_bytes=generated_image,
            request_id=request_id,
            original_ref=original_image_ref,
            extension = original_extension
        )

        #Devolver la referencia de donde está guardada la imagen
        return (f"Image generated and uploaded to: {generated_image_url}", 200)

    #Si algo falla, devolver el error
    except Exception as e:
        return (f"Error processing request: {str(e)}", 500) 

def download_image_from_gcs(image_ref: str) -> tuple[bytes, str]:
    """Descarga la imagen desde Google Cloud Storage."""
    try:
        # Extraer el nombre del bucket y la ruta del blob desde la url de referencia
        bucket_name = image_ref.split('/')[2]
        blob_name = '/'.join(image_ref.split('/')[3:])
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(blob_name)

        # Descargar el contenido en bytes y detectar la extensión original del archivo
        image_bytes = blob.download_as_bytes()
        _, extension = os.path.splitext(blob_name)

        # Devolver la imagen en bytes y su extensión para mantenerla en la imagen editada
        return image_bytes, extension.lower()

    # Si algo falla, devuelve el error
    except Exception as e:
        raise RuntimeError(f"Error downloading image from GCS: {str(e)}")

def generate_image_with_ai(prompt: str, base_image_gcs_uri: str, original_extension: str) -> bytes:
    """Genera imagen usando Vertex AI"""
    try:
        # Modelo a utilizar para generar la imagen
        model_name = "gemini-2.0-flash-preview-image-generation"

        # Nombre de la imagen a generar y su extensión
        image_mime_type = f"image/{original_extension[1:]}"
        if original_extension.lower() == ".jpg":
            image_mime_type = "image/jpeg"
        elif original_extension.lower() == ".png":
            image_mime_type = "image/png"
        elif original_extension.lower() == ".webp":
            image_mime_type = "image/webp"

        # Crea el objeto Part desde la URI de GCS
        image_part = types.Part.from_uri(
            file_uri=base_image_gcs_uri,
            mime_type=image_mime_type,
        )

        # Preparar prompt 
        contents = [
            types.Content(
                role="user",
                parts=[
                    image_part,
                    types.Part.from_text(text=prompt)
                ]
            )
        ]

        # Configuraciones para la IA (los SAFETYSETTINGS son obligatorios)
        generate_content_config = types.GenerateContentConfig(
            temperature=1,
            top_p=0.95,
            max_output_tokens=3500,
            response_modalities=["TEXT", "IMAGE"],
            safety_settings=[
                types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_IMAGE_HATE", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_IMAGE_DANGEROUS_CONTENT", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_IMAGE_HARASSMENT", threshold="OFF"),
                types.SafetySetting(category="HARM_CATEGORY_IMAGE_SEXUALLY_EXPLICIT", threshold="OFF"),
            ], 
        )

        # Generar la imagen y recuperarla ya que se encuentra en chunks
        generated_image_bytes = None
        for chunk in genai_client.models.generate_content_stream(
            model=model_name,
            contents=contents,
            config=generate_content_config,
        ):
            print(chunk.candidates[0].content.parts)
            if chunk.candidates:
                candidate = chunk.candidates[0] # Asumiendo el primer candidato
                if candidate.content and candidate.content.parts:
                    for part in candidate.content.parts:
                        # Si ha generado correctamente debería tener campo 'inline_data'
                        if hasattr(part, 'inline_data') and part.inline_data:
                            generated_image_bytes = part.inline_data.data
                            break # Ha encontrafdo una imagen por lo que salimos del bucle al completo
            if generated_image_bytes:
                break # Ha encontrafdo una imagen por lo que salimos del bucle al completo

        # Si no ha encontrado ninguna imagen generada, lanza un error
        if not generated_image_bytes:
            raise RuntimeError("No image data found in the AI response. The model may not have generated an image, or filters blocked it.")

        return generated_image_bytes

    except Exception as e:
        raise RuntimeError(f"Error generando imagen: {str(e)}")

def upload_to_gcs(image_bytes: bytes, request_id: str, original_ref: str, extension: str) -> str:
    """Sube imagen generada a Google Cloud Storage"""
    try:
       
        # Define el nombre funal del archivo 
        file_name = f"{request_id}{extension}"
        
        # Crea el blob en la ruta "edited/" donde se subirá la imagen editada
        bucket = storage_client.bucket(BUCKET_NAME)
        blob = bucket.blob(f"edited/{file_name}")
        
        # Sube el archivo al bucket 
        blob.upload_from_string(
            image_bytes, 
            content_type=f"image/{extension[1:]}"
        )
        
        # Devuelve la ruta del archivo en gcs
        return f"gs://{BUCKET_NAME}/{file_name}"
    
    # Si algo falla, devuelve el error
    except Exception as e:
        raise RuntimeError(f"Error subiendo imagen: {str(e)}")