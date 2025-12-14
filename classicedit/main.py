import functions_framework
from PIL import Image, ImageEnhance
import numpy as np
import cv2
import json
from google.cloud import storage
import io
import os


#  Per cridar la funcio desde un terminal utilitzar una comanda del estil:
#curl -X POST "https://classicedit-1009544784389.europe-west1.run.app" -H "Authorization: bearer $(gcloud auth print-identity-token)" -H "Content-Type: application/json" -d '{"orden": "rotar imagen", "valor": 180, "imageRef":"gs://phantomedit-images/test.jpg", "requestId": 1}'



# Aquesta funcio rep una imatge PIL, i una commanda de tipus diccionari, on tenim l'ordre a executar i el valor numeric si el necessita
def proccess_images(image, command):

    # Definim la nova imatge com a -1 per en cas de no tenir comanda valida donar un error.
    new_image = -1

    # Convertim la imatge a espai de color RGB
    image = image.convert("RGB")
    
    # Estructura estil "switch" amb totes les ordres diferents admeses, facilment ampliable si volguesim afegir mes coses 
    if   command["orden"] == "bajar brillo":
        valor = float(command["valor"])
        enhancer = ImageEnhance.Brightness(image)
        new_image = enhancer.enhance(1-valor/100)

    elif command["orden"] == "subir brillo":
        valor = float(command["valor"])
        enhancer = ImageEnhance.Brightness(image)
        new_image = enhancer.enhance(1+valor/100)
        

    elif command["orden"] == "bajar contraste":
        valor = float(command["valor"])
        enhancer = ImageEnhance.Contrast(image)
        new_image = enhancer.enhance(1-valor/100)
    
    elif command["orden"] == "subir contraste":
        valor = float(command["valor"])
        enhancer = ImageEnhance.Contrast(image)
        new_image = enhancer.enhance(1+valor/100)

    elif command["orden"] == "cambiar a blanco y negro":
        new_image = Image.fromarray(cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY), mode="L")
        

    elif command["orden"] == "invertir colores":
        new_image = Image.fromarray(255 - np.array(image))
        

    elif command["orden"] == "rotar imagen":
        valor = float(command["valor"])
        new_image = image.rotate(valor, expand=True)

    elif command["orden"] == "subir saturacion":
        valor = float(command["valor"])
        enhancer = ImageEnhance.Color(image)
        new_image = enhancer.enhance(1+valor/100)

    elif command["orden"] == "bajar saturacion":
        valor = float(command["valor"])
        enhancer = ImageEnhance.Color(image)
        new_image = enhancer.enhance(1-valor/100)
    
    # Retornem la nova imatge, o -1 en cas d'ordre invalida
    return new_image


# Funcio per descarregar coses del cloud_storage, com a parametres passem el nom del bucket on guardem les imatges, el path de la imatge dins del bucket, i el storage_client
def download_blob_as_image(bucket_name, blob_name, storage_client):
    try:

        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(blob_name)
        image_bytes = blob.download_as_bytes()
        image = Image.open(io.BytesIO(image_bytes))
        return image
    except Exception as e:
        raise Exception("Couldn't download image")

# Funcio per pujar l'imatge resultant al cloud_storage, com a parametres tenim, el format de la imatge, el nom del bucket, l'imatge PIL, el path desti i el storage_client
def upload_pil_image_to_gcs(pil_format, bucket_name, new_image, destination_blob_name, storage_client):
    try:
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(destination_blob_name)
        img_byte_arr = io.BytesIO()
        if new_image.mode == 'RGBA' and pil_format == 'JPEG':
            new_image = new_image.convert('RGB') 
        new_image.save(img_byte_arr, format=pil_format)
        img_byte_arr.seek(0) 
        blob.upload_from_file(img_byte_arr, content_type=Image.MIME.get(pil_format))
        return f"gs://{bucket_name}/{destination_blob_name}"
    except Exception as e:
        raise Exception("Couldn't upload image")


# Funcio d'entrada quan es crida la funcio per https.
@functions_framework.http
def entry_point(request):
    command = request.get_json(silent=True)
    # Comprobem que tenim una comanda
    if not command:
        print("Invalid JSON payload")
        return {"error": "Invalid JSON payload"}, 400
    # Comprobem que el path origen de la imatge existeix i te un format valid
    if not command.get("imageRef") or not command.get("imageRef").startswith("gs://"):
        print("imageRef must be a valid GCS URI (e.g., gs://bucket/path/to/image.jpg)")
        return {"error": "imageRef must be a valid GCS URI (e.g., gs://bucket/path/to/image.jpg)"}, 400
    
    print("Valid JSON payload")
    # Definim el storage_client
    storage_client = storage.Client()

    # Separem el path complet de la imatge en el bucket_name i el blob_name (path de la imatge dins del bucket)
    bucket_name, blob_name = command["imageRef"].replace("gs://", "").split("/", 1)

    # Descarreguem la imatge
    image = download_blob_as_image(bucket_name, blob_name, storage_client)
    
    # Obtenim el format de la imatge i definim el path on la guardarem, per defecte guardem les imatges sempre a: bucket_name+"/edited/" + command[requestID]+ext.
    destination_blob_name = "edited/" + str(command["requestId"])
    ext = os.path.splitext(blob_name)[1].lower()
    if ext == ".png":
        pil_format = "PNG"
    elif ext in [".jpg", ".jpeg"]:
        pil_format = "JPEG"
    elif ext == ".bmp":
        pil_format = "BMP"
    else:
        pil_format = "JPEG"
        ext = ".jpg"
    destination_blob_name += ext

    # Obtenim la nova imatge
    new_image = proccess_images(image, command)

    # Comprobem que el resultat obtingut es una imatge
    if type(new_image) == Image.Image:
        # Carreguem imatge al bucket
        upload_pil_image_to_gcs(pil_format, bucket_name, new_image, destination_blob_name, storage_client)
        # Retornem missate d'exit
        return {"status": "success", "message": "Image processed successfully"}, 200
    elif new_image == -1:
        # Retornem error informat d'ordre invalida
        return {"status": "error", "message": "Image processing failed, invalid order", "details": command}, 500
    else:
        # Retornem error desconegut
        return {"status": "error", "message": "Image processing failed, unknown error", "details": command}, 500



# Funcio utilitzada quan feiem proves, no fa cas al request i llegeix sempre el fitxer test.json
@functions_framework.http
def test(req):

    try:
        with open("test.json", 'r') as f:
            command = json.load(f)
    except FileNotFoundError:
        print(f"Error: File not found at {file_path}")
        return None
    except json.JSONDecodeError:
        print(f"Error: Could not decode JSON from {file_path}")
        return None
    
    storage_client = storage.Client()
    bucket_name, blob_name = command["imageRef"].replace("gs://", "").split("/", 1)

    image = download_blob_as_image(bucket_name, blob_name, storage_client)
    

    destination_blob_name = str(command["requestId"])
    ext = os.path.splitext(blob_name)[1].lower()
    if ext == ".png":
        pil_format = "PNG"
    elif ext in [".jpg", ".jpeg"]:
        pil_format = "JPEG"
    elif ext == ".bmp":
        pil_format = "BMP"
    else: 
        pil_format = "JPEG"
        ext = ".jpg"
    destination_blob_name += ext

    new_image = proccess_images(image, command)

    if type(new_image) == Image.Image:
        upload_pil_image_to_gcs(pil_format, bucket_name, new_image, destination_blob_name, storage_client)
        return {"status": "success", "message": "Image processed successfully"}, 200
    elif new_image == -1:
        return {"status": "error", "message": "Image processing failed, invalid order", "details": command}, 500
    else:
        return {"status": "error", "message": "Image processing failed, unknown error", "details": command}, 500

