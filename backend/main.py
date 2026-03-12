import io
import numpy as np
import requests
from flask import Flask, request, jsonify
from flask_cors import CORS
from tensorflow.keras.models import load_model
from PIL import Image
import os

app = Flask(__name__)
CORS(app)

# --------------------------
# Load Trained Model
# --------------------------
model_path = "deepfake_mobilenetv2.h5"
if not os.path.exists(model_path):
    raise FileNotFoundError(f"{model_path} not found. Upload your model first!")

try:
    model = load_model(model_path)
    print("Model loaded successfully")
except Exception as e:
    print("Model load failed:", e)
    model = None

# --------------------------
# Image Preprocessing
# --------------------------
def preprocess_image(img):
    """
    Resize image to 224x224, normalize, expand dims for model
    """
    img = img.resize((224, 224))
    img_array = np.array(img).astype('float32') / 255.0
    img_array = np.expand_dims(img_array, axis=0)
    return img_array

# --------------------------
# Home Route
# --------------------------
@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "service": "Deepfake Prediction API",
        "status": "running"
    })

# --------------------------
# Prediction Route
# --------------------------
@app.route("/predict", methods=["POST"])
def predict():
    if model is None:
        return jsonify({"error": "Model not loaded"}), 500

    try:
        # Check if file is uploaded
        if "file" in request.files:
            file = request.files["file"]
            if file.filename == "":
                return jsonify({"error": "No file selected"}), 400
            img = Image.open(file).convert("RGB")

        # Optional: image URL support
        elif request.json and "image_url" in request.json:
            image_url = request.json["image_url"]
            response = requests.get(image_url)
            img = Image.open(io.BytesIO(response.content)).convert("RGB")

        else:
            return jsonify({"error": "No image provided"}), 400

        # Preprocess and predict
        img_array = preprocess_image(img)
        prediction = float(model.predict(img_array)[0][0])

        # Map probability to labels
        if prediction > 0.5:
            result = "Fake"
            confidence = prediction * 100
        else:
            result = "Real"
            confidence = (1 - prediction) * 100

        return jsonify({
            "result": result,
            "confidence": round(confidence, 2),
            "probability": round(prediction * 100, 2)
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500
from sklearn.metrics import confusion_matrix, precision_score, recall_score, f1_score

# Example precomputed metrics
# You can replace these with your actual test dataset evaluation
y_true = [0,0,1,1,0,1,0,1,1,0]  # sample true labels
y_pred = [0,0,1,1,0,1,1,1,0,0]  # sample predicted labels

@app.route("/metrics", methods=["GET"])
def metrics():
    try:
        f1 = f1_score(y_true, y_pred)
        precision = precision_score(y_true, y_pred, average=None).tolist()  # per class
        recall = recall_score(y_true, y_pred, average=None).tolist()
        cm = confusion_matrix(y_true, y_pred).tolist()
        return jsonify({
            "f1_score": round(f1, 2),
            "precision": precision,
            "recall": recall,
            "confusion_matrix": cm
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
# --------------------------
# Run Flask App
# --------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)