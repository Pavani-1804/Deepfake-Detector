import io
import numpy as np
import os
import base64
import cv2
from io import BytesIO

from flask import Flask, request, jsonify
from flask_cors import CORS

import tensorflow as tf
from tensorflow.keras.models import load_model, Model
from tensorflow.keras.utils import register_keras_serializable

from PIL import Image

# NEW IMPORTS (FOR LIME)
from lime import lime_image
from skimage.segmentation import mark_boundaries

# --------------------------
# Flask Setup
# --------------------------
app = Flask(__name__)
CORS(app)

# --------------------------
# CUSTOM LAYER (IMPORTANT)
# --------------------------
@register_keras_serializable()
class FrequencyAttention(tf.keras.layers.Layer):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def call(self, inputs):
        return inputs

# --------------------------
# LOAD MODEL
# --------------------------
model_path = "mobilenetv2_fake_detector.keras"

if not os.path.exists(model_path):
    raise FileNotFoundError(f"Model file not found at: {model_path}")

model = load_model(
    model_path,
    custom_objects={"FrequencyAttention": FrequencyAttention},
    compile=False
)

print("✅ Model loaded successfully")
print("Input shape:", model.input_shape)

# --------------------------
# PREPROCESS
# --------------------------
def preprocess_image(img):
    img = img.resize((224, 224))
    img_array = np.array(img).astype("float32") / 255.0
    return np.expand_dims(img_array, axis=0)

# --------------------------
# 🔥 GRAD-CAM (YOUR ORIGINAL - UNCHANGED)
# --------------------------
def get_gradcam(model, img_array):
    try:
        last_conv_layer = None

        for layer in reversed(model.layers):
            try:
                if len(layer.output_shape) == 4:
                    last_conv_layer = layer
                    break
            except:
                continue

        if last_conv_layer is None:
            print("❌ No Conv layer found")
            return None

        grad_model = Model(
            inputs=model.inputs,
            outputs=[last_conv_layer.output, model.output]
        )

        with tf.GradientTape() as tape:
            conv_outputs, predictions = grad_model(img_array)
            loss = predictions[:, 0]

        grads = tape.gradient(loss, conv_outputs)

        if grads is None:
            print("❌ Gradients are None")
            return None

        pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))
        conv_outputs = conv_outputs[0]

        heatmap = tf.reduce_sum(pooled_grads * conv_outputs, axis=-1)
        heatmap = np.maximum(heatmap, 0)
        heatmap = heatmap / (np.max(heatmap) + 1e-8)

        heatmap = cv2.resize(heatmap.numpy(), (224, 224))
        heatmap = np.uint8(255 * heatmap)
        heatmap = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)

        original = np.uint8(255 * img_array[0])
        superimposed = cv2.addWeighted(original, 0.65, heatmap, 0.35, 0)

        pil_img = Image.fromarray(superimposed)
        buffer = BytesIO()
        pil_img.save(buffer, format="JPEG")

        return base64.b64encode(buffer.getvalue()).decode()

    except Exception as e:
        print("❌ Grad-CAM error:", e)
        return None

# --------------------------
# 🟢 LIME EXPLANATION (NEW - WORKING ALTERNATIVE)
# --------------------------
def get_lime_explanation(model, img):
    try:
        explainer = lime_image.LimeImageExplainer()

        img_resized = img.resize((224, 224))
        img_np = np.array(img_resized)

        def predict_fn(images):
            images = np.array(images).astype("float32") / 255.0
            preds = model.predict(images, verbose=0)
            return np.hstack([preds, 1 - preds])

        explanation = explainer.explain_instance(
            img_np,
            predict_fn,
            top_labels=1,
            hide_color=0,
            num_samples=1000
        )

        temp, mask = explanation.get_image_and_mask(
            explanation.top_labels[0],
            positive_only=True,
            num_features=5,
            hide_rest=False
        )

        lime_img = mark_boundaries(temp / 255.0, mask)
        lime_img = np.uint8(255 * lime_img)

        pil_img = Image.fromarray(lime_img)
        buffer = BytesIO()
        pil_img.save(buffer, format="JPEG")

        return base64.b64encode(buffer.getvalue()).decode()

    except Exception as e:
        print("❌ LIME error:", e)
        return None

# --------------------------
# PREDICT WITH GRAD-CAM
# --------------------------
@app.route("/predict_with_cam", methods=["POST"])
def predict_with_cam():
    try:
        if "file" not in request.files:
            return jsonify({"error": "No image provided"}), 400

        file = request.files["file"]
        img = Image.open(file).convert("RGB")

        x = preprocess_image(img)
        pred = float(model.predict(x, verbose=0)[0][0])

        label = "Real" if pred > 0.5 else "Fake"
        confidence = pred * 100 if pred > 0.5 else (1 - pred) * 100

        gradcam = get_gradcam(model, x)

        return jsonify({
            "result": label,
            "confidence": round(confidence, 2),
            "probability": round(pred * 100, 2),
            "gradcam": f"data:image/jpeg;base64,{gradcam}" if gradcam else None
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --------------------------
# SIMPLE PREDICT
# --------------------------
@app.route("/predict", methods=["POST"])
def predict():
    try:
        if "file" not in request.files:
            return jsonify({"error": "No image provided"}), 400

        file = request.files["file"]
        img = Image.open(file).convert("RGB")

        x = preprocess_image(img)
        pred = float(model.predict(x, verbose=0)[0][0])

        label = "Real" if pred > 0.5 else "Fake"
        confidence = pred * 100 if pred > 0.5 else (1 - pred) * 100

        return jsonify({
            "result": label,
            "confidence": round(confidence, 2),
            "probability": round(pred * 100, 2)
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --------------------------
# RUN SERVER
# --------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)