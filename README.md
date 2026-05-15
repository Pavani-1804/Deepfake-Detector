# 🧠 Deepfake Image Detection System

### Website + Chrome Extension

AI-powered deep learning system for detecting manipulated (deepfake) images in real time using MobileNetV2, implemented as both a web application and Chrome extension.

**Developed by:**

- G. Yogitha Surya Viswanadh (N210255)
- T. Venkata Pavani (N210128)
- B. Manasa (N210483)
- D. Sneha Latha (N210845)  
  📍 RGUKT Nuzvid — April 2026

---

# 📌 Abstract

Deepfake technology generates highly realistic fake images using AI, leading to misinformation, identity fraud, and cybercrime.

This system uses a **MobileNetV2-based deep learning model** to classify images as **Real or Fake**. It is deployed as:

- 🌐 Web Application (image upload detection)
- 🧩 Chrome Extension (real-time browser detection)

The system provides fast, accurate, and user-friendly deepfake detection.

---

# 🎯 Features

- 🧠 MobileNetV2-based deep learning model
- 🌐 Web interface for image upload
- 🧩 Chrome Extension for real-time detection
- ⚡ Fast inference (< 2 seconds)
- 📊 Confidence score output
- 🔐 Optional login-based PDF report generation
- 🎨 Simple and responsive UI

---

# 🏗️ System Workflow

1. User uploads/selects image (web or browser)
2. Image sent to Flask backend API
3. Image preprocessing (resize, normalize, tensor conversion)
4. Model predicts Real or Fake
5. Output displayed with confidence score

---

# 📊 Algorithm

1. Start system
2. Input image
3. Send image to server
4. Preprocess image:
   - Resize to 224×224
   - Convert to RGB
   - Normalize pixel values (0–1)
5. Convert to tensor format
6. Load trained MobileNetV2 model
7. Predict probability (p)
8. If p > 0.5 → Real Image  
   Else → Fake Image
9. Display result
10. Stop

---

# 🛠️ Technologies Used

- Frontend: React, Tailwind CSS, Vite, HTML, CSS, JavaScript
- Backend: Flask (Python)
- Chrome Extension: Manifest V3
- ML Framework: TensorFlow, Keras
- Libraries: NumPy, PIL
- Database: SQLite / MySQL

---

# 📊 Dataset

- CelebDF Dataset
- Kaggle Deepfake Dataset
- GAN-generated images (self-created dataset)

---

# ⚙️ Hardware Requirements

- Intel i5 / i7 processor
- 8GB RAM or above
- GPU optional (recommended)

---

# 📈 Results

- Accuracy: 97% – 98%
- Fast prediction: < 2 seconds
- Real-time browser detection via Chrome Extension

---

# 📌 Research Gap Solved

- Existing models are heavy and slow
- No real-time browser integration
- Not user-friendly for non-technical users

✔ This system provides a lightweight, fast, and browser-based solution.

---

# 🧩 System Components

## 🌐 Web Application

- Upload image manually
- View prediction result
- Download report (optional)

## 🧩 Chrome Extension

- Detect images directly from web pages
- Send to backend API
- Show instant result popup

---

# 🔍 Use Cases

- Social media fake image detection
- News verification
- Cybercrime investigation
- Browser-based image authenticity checking

---

# ⚠️ Limitations

- Works only on images (not video yet)
- Requires backend connection
- May misclassify highly edited real images

---

# 🚀 Future Scope

- 🎥 Video deepfake detection
- 📱 Mobile app version
- 🌐 Social media integration
- 🧠 Transformer-based models
- ⚡ Edge AI deployment (TensorFlow Lite)

---

# 📚 References

- MobileNetV2 – Sandler et al., 2018
- Xception – Chollet, 2017
- VGGNet – Simonyan & Zisserman, 2015
- FaceForensics++ Dataset – Rossler et al., 2019
- TensorFlow Documentation
- Keras Documentation

---

# 🏁 Conclusion

This project implements a **deepfake image detection system using MobileNetV2** with both **web and Chrome extension support**.

It achieves **high accuracy (97–98%)**, fast inference, and real-time detection, making it suitable for real-world cybersecurity applications.
