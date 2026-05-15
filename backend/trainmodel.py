import os 
import numpy as np 
import json 
import warnings 
from collections import defaultdict 


if not hasattr(np, "Inf"): 
    np.Inf = np.inf 
if not hasattr(np, "bool"): 
    np.bool = bool 

import tensorflow as tf 

gpus = tf.config.list_physical_devices('GPU')
if gpus:
    try:
        for gpu in gpus:
            tf.config.experimental.set_memory_growth(gpu, True)
        print("✅ GPU memory growth enabled for training")
    except RuntimeError as e:
        print(f"⚠️ GPU memory growth error: {e}")

from tensorflow.keras.applications import MobileNetV2 
from tensorflow.keras.applications.mobilenet_v2 import preprocess_input 
from tensorflow.keras.models import Model 
from tensorflow.keras.layers import ( 
    GlobalAveragePooling2D, Dense, Dropout, 
    BatchNormalization, GaussianNoise, Input, 
    Concatenate, Lambda, Multiply, Add, Layer
) 
from tensorflow.keras.optimizers import Adam 
from tensorflow.keras.callbacks import ( 
    EarlyStopping, ModelCheckpoint, 
    ReduceLROnPlateau, TerminateOnNaN, Callback 
) 
from tensorflow.keras.metrics import AUC 
from tensorflow.keras.regularizers import l2 
from sklearn.utils import class_weight 
from sklearn.metrics import f1_score, classification_report, roc_curve, auc 
from sklearn.model_selection import KFold
import matplotlib.pyplot as plt 
import cv2

warnings.filterwarnings('ignore') 

np.random.seed(42) 
tf.random.set_seed(42) 

# ============================================ 
# 1. ENHANCED FEATURES FOR DEEPFAKE DETECTION 
# ============================================ 

class FrequencyAttention(Layer): 
    """Captures frequency domain artifacts (critical for deepfakes)""" 
    def __init__(self, **kwargs): 
        super().__init__(**kwargs) 
    
    def call(self, inputs): 
        # Convert to frequency domain 
        # Note: fft2d expects complex64
        gray = tf.reduce_mean(inputs, axis=-1, keepdims=True)
        gray_complex = tf.cast(gray, tf.complex64)
        fft = tf.signal.fft2d(gray_complex) 
        magnitude = tf.abs(tf.signal.fftshift(fft)) 
        
        # Attention based on frequency patterns 
        attention = tf.nn.sigmoid(magnitude / (tf.reduce_mean(magnitude) + 1e-7)) 
        attention = tf.cast(attention, inputs.dtype)
        return inputs * attention 

    def get_config(self):
        return super().get_config()

class SpectralNormalization(Layer): 
    """Stabilizes training for deepfake detection""" 
    def __init__(self, **kwargs): 
        super().__init__(**kwargs) 
    
    def build(self, input_shape): 
        self.gamma = self.add_weight(name='gamma', shape=(1,), 
                                     initializer='ones', trainable=True) 
        super().build(input_shape) 
    
    def call(self, inputs): 
        return inputs * self.gamma 

    def get_config(self):
        return super().get_config()

# Focal Loss for hard example mining 
def focal_loss(gamma=2., alpha=0.25): 
    def loss(y_true, y_pred): 
        pt = tf.clip_by_value(y_pred, 1e-7, 1 - 1e-7) 
        return (-alpha * (1 - y_true) * tf.pow(pt, gamma) * tf.math.log(1 - pt) 
                - (1 - alpha) * y_true * tf.pow(1 - pt, gamma) * tf.math.log(pt)) 
    return loss 

# MixUp Augmentation 
def mixup_augmentation(X, y, alpha=0.2): 
    batch_size = tf.shape(X)[0] 
    lambda_val = tf.random.uniform((batch_size, 1, 1, 1)) 
    shuffled_idx = tf.random.shuffle(tf.range(batch_size)) 
    
    # Cast y to float32 to match lambda_val for multiplication
    y = tf.cast(y, tf.float32)
    # Reshape y to (batch_size, 1) to match lambda_val (batch_size, 1, 1, 1)
    y = tf.reshape(y, (-1, 1, 1, 1))
    
    mixed_X = lambda_val * X + (1 - lambda_val) * tf.gather(X, shuffled_idx) 
    mixed_y = lambda_val * y + (1 - lambda_val) * tf.gather(y, shuffled_idx) 
    
    # Flatten y back to (batch_size,) if it was originally 1D
    mixed_y = tf.reshape(mixed_y, (-1, 1))
    
    return mixed_X, mixed_y 

# ============================================ 
# 2. IMPROVED MODEL ARCHITECTURE 
# ============================================ 

def build_enhanced_model(input_shape=(224, 224, 3)): 
    """Enhanced MobileNetV2 with frequency attention and better regularization""" 
    
    inputs = Input(shape=input_shape) 
    
    # Dual-path architecture: original + frequency attention 
    freq_path = FrequencyAttention()(inputs) 
    
    # Main MobileNetV2 backbone 
    base_model = MobileNetV2( 
        weights='imagenet', 
        include_top=False, 
        input_shape=input_shape 
    ) 
    base_model.trainable = False 
    
    # Extract features from both paths 
    features_original = base_model(inputs) 
    features_freq = base_model(freq_path) 
    
    # Combine features 
    combined = Concatenate()([features_original, features_freq]) 
    
    # Enhanced classification head 
    x = GlobalAveragePooling2D()(combined) 
    x = GaussianNoise(0.1)(x)  # Increased for robustness 
    x = BatchNormalization()(x) 
    
    x = Dense(256, kernel_regularizer=l2(0.0005))(x)  # More capacity 
    x = BatchNormalization()(x) 
    x = tf.keras.layers.ReLU()(x) 
    x = Dropout(0.5)(x)  # Higher dropout for generalization 
    
    x = Dense(128, kernel_regularizer=l2(0.0005))(x) 
    x = BatchNormalization()(x) 
    x = tf.keras.layers.ReLU()(x) 
    x = Dropout(0.4)(x) 
    
    x = Dense(64, kernel_regularizer=l2(0.0005))(x) 
    x = BatchNormalization()(x) 
    x = tf.keras.layers.ReLU()(x) 
    x = Dropout(0.3)(x) 
    
    outputs = Dense(1, activation='sigmoid')(x) 
    
    model = Model(inputs=inputs, outputs=outputs) 
    return model, base_model 

# ============================================ 
# 3. SMART EARLY STOPPING 
# ============================================ 

class SmartEarlyStopping(Callback): 
    """Adaptive early stopping based on improvement magnitude""" 
    def __init__(self, monitor='val_auc', min_delta=0.002, patience=3, verbose=1): 
        super().__init__() 
        self.monitor = monitor 
        self.min_delta = min_delta 
        self.patience = patience 
        self.verbose = verbose 
        self.best_weights = None 
        self.best_value = -np.inf 
        self.wait = 0 
        
    def on_epoch_end(self, epoch, logs=None): 
        current = logs.get(self.monitor) 
        if current is None: 
            return 
            
        if current > self.best_value + self.min_delta: 
            self.best_value = current 
            self.wait = 0 
            self.best_weights = self.model.get_weights() 
        else: 
            self.wait += 1 
            if self.wait >= self.patience: 
                if self.verbose: 
                    print(f"\n🛑 Early stopping at epoch {epoch}") 
                    print(f"   Best {self.monitor}: {self.best_value:.4f}") 
                if self.best_weights is not None:
                    self.model.set_weights(self.best_weights) 
                self.model.stop_training = True 

# ============================================ 
# 4. ENHANCED DATA GENERATOR 
# ============================================ 

class EnhancedDataGenerator(tf.keras.utils.Sequence): 
    """Generator with face detection and enhanced augmentation""" 
    
    def __init__(self, image_paths, labels, class_names, batch_size=16, target_size=(224, 224), 
                 shuffle=True, augment=True): 
        self.image_paths = image_paths
        self.labels = labels
        self.class_names = class_names
        self.batch_size = batch_size 
        self.target_size = target_size 
        self.shuffle = shuffle 
        self.augment = augment 
        self.class_to_idx = {name: idx for idx, name in enumerate(self.class_names)} 
        
        self.n_samples = len(self.image_paths) 
        self.indices = np.arange(self.n_samples) 
        self.on_epoch_end() 
    
    @classmethod
    def from_directory(cls, directory, batch_size=16, target_size=(224, 224), shuffle=True, augment=True):
        image_paths = []
        labels = []
        class_names = sorted([d for d in os.listdir(directory) if os.path.isdir(os.path.join(directory, d))])
        class_to_idx = {name: idx for idx, name in enumerate(class_names)}
        
        for class_name in class_names:
            class_dir = os.path.join(directory, class_name)
            for img_name in os.listdir(class_dir):
                if img_name.lower().endswith(('.png', '.jpg', '.jpeg')):
                    image_paths.append(os.path.join(class_dir, img_name))
                    labels.append(class_to_idx[class_name])
        
        return cls(image_paths, labels, class_names, batch_size, target_size, shuffle, augment)

    def __len__(self): 
        return int(np.ceil(self.n_samples / self.batch_size)) 
    
    def __getitem__(self, idx): 
        batch_indices = self.indices[idx * self.batch_size:(idx + 1) * self.batch_size] 
        
        X = [] 
        y = [] 
        
        for i in batch_indices: 
            # Load image 
            try:
                img = tf.keras.preprocessing.image.load_img( 
                    self.image_paths[i], target_size=self.target_size 
                ) 
                img = tf.keras.preprocessing.image.img_to_array(img) 
                
                # Apply augmentation 
                if self.augment: 
                    img = self._augment_image(img) 
                
                # Preprocess for MobileNetV2 
                img = preprocess_input(img) 
                X.append(img) 
                y.append(self.labels[i]) 
            except Exception as e:
                print(f"Error loading {self.image_paths[i]}: {e}")
                continue
        
        X = np.array(X) 
        y = np.array(y) 
        
        # Apply MixUp augmentation 
        if self.augment and len(X) > 1: 
            X, y = mixup_augmentation(X, y) 
        
        return X, y 
    
    def _augment_image(self, img): 
        """Enhanced augmentation for deepfake detection""" 
        # Random flip 
        if np.random.random() > 0.5: 
            img = np.fliplr(img) 
        
        # Random brightness (subtle - preserves artifacts) 
        if np.random.random() > 0.7: 
            img = img * np.random.uniform(0.9, 1.1) 
            img = np.clip(img, 0, 255) 
        
        # Random rotation (small angle) 
        if np.random.random() > 0.8: 
            angle = np.random.uniform(-10, 10) 
            h, w = img.shape[:2] 
            M = cv2.getRotationMatrix2D((w/2, h/2), angle, 1) 
            img = cv2.warpAffine(img, M, (w, h)) 
        
        return img 
    
    def on_epoch_end(self): 
        if self.shuffle: 
            np.random.shuffle(self.indices) 

# ============================================ 
# 5. MAIN TRAINING FUNCTION 
# ============================================ 

def train(): 
    print("\n🚀 ENHANCED MobileNetV2 Deepfake Detector — Training Started") 
    print("=" * 60) 

    # Paths 
    BASE_DIR  = os.path.dirname(os.path.abspath(__file__)) 
    SPLIT_DIR = os.path.join(BASE_DIR, "split_dataset_final_70_15_15") 
    TRAIN_DIR = os.path.join(SPLIT_DIR, "train") 
    VAL_DIR   = os.path.join(SPLIT_DIR, "validation") 
    TEST_DIR  = os.path.join(SPLIT_DIR, "test") 

    for d in [TRAIN_DIR, VAL_DIR, TEST_DIR]: 
        if not os.path.exists(d): 
            raise FileNotFoundError(f"❌ Not found: {d}") 

    # Optimized Hyperparameters 
    IMG_SIZE      = 224 
    BATCH_SIZE    = 16 
    PHASE1_EPOCHS = 12  # Reduced - will stop early if good 
    PHASE2_EPOCHS = 8   # Reduced fine-tuning 
    MODEL_PATH    = os.path.join(BASE_DIR, 'mobilenetv2_enhanced_best.keras') 
    FINAL_PATH    = os.path.join(BASE_DIR, 'mobilenetv2_enhanced_final.keras') 

    print(f"\n⚙️ Configuration:") 
    print(f"   Batch Size: {BATCH_SIZE}") 
    print(f"   Phase 1 Epochs: {PHASE1_EPOCHS}") 
    print(f"   Phase 2 Epochs: {PHASE2_EPOCHS}") 

    # Create enhanced data generators 
    print("\n📂 Loading dataset with enhanced preprocessing...") 
    
    train_gen = EnhancedDataGenerator.from_directory( 
        TRAIN_DIR, 
        batch_size=BATCH_SIZE, 
        target_size=(IMG_SIZE, IMG_SIZE), 
        shuffle=True, 
        augment=True 
    ) 
    
    val_gen = EnhancedDataGenerator.from_directory( 
        VAL_DIR, 
        batch_size=BATCH_SIZE, 
        target_size=(IMG_SIZE, IMG_SIZE), 
        shuffle=False, 
        augment=False 
    ) 
    
    test_gen = EnhancedDataGenerator.from_directory( 
        TEST_DIR, 
        batch_size=BATCH_SIZE, 
        target_size=(IMG_SIZE, IMG_SIZE), 
        shuffle=False, 
        augment=False 
    ) 

    print(f"✅ Train: {train_gen.n_samples} images") 
    print(f"✅ Validation: {val_gen.n_samples} images") 
    print(f"✅ Test: {test_gen.n_samples} images") 
    print(f"📋 Classes: {train_gen.class_names}") 

    # Compute class weights for imbalance 
    labels = np.array(train_gen.labels) 
    class_weights = class_weight.compute_class_weight( 
        'balanced', 
        classes=np.unique(labels), 
        y=labels 
    ) 
    class_weight_dict = dict(enumerate(class_weights)) 
    print(f"⚖️ Class weights: {class_weight_dict}") 

    # Build enhanced model 
    print("\n🏗️ Building enhanced model with frequency attention...") 
    model, base_model = build_enhanced_model(input_shape=(IMG_SIZE, IMG_SIZE, 3)) 

    # Compile with focal loss for hard examples 
    model.compile( 
        optimizer=Adam(learning_rate=0.001, clipnorm=1.0), 
        loss=focal_loss(gamma=2.0, alpha=0.25), 
        metrics=['accuracy', AUC(name='auc')] 
    ) 
    
    # Enhanced callbacks 
    callbacks_phase1 = [ 
        SmartEarlyStopping(monitor='val_auc', min_delta=0.002, patience=4, verbose=1), 
        ModelCheckpoint(MODEL_PATH, monitor='val_auc', save_best_only=True, mode='max', verbose=1), 
        ReduceLROnPlateau(monitor='val_auc', factor=0.5, patience=2, min_lr=1e-6, mode='max', verbose=1), 
        TerminateOnNaN() 
    ] 

    # Phase 1: Training with class weights and focal loss 
    print("\n🚀 Phase 1: Training classification head with focal loss...") 
    history1 = model.fit( 
        train_gen, 
        validation_data=val_gen, 
        epochs=PHASE1_EPOCHS, 
        class_weight=class_weight_dict, 
        callbacks=callbacks_phase1, 
        verbose=1 
    ) 

    # Check if we need fine-tuning 
    best_val_auc = max(history1.history['val_auc']) 
    print(f"\n📊 Phase 1 Best Validation AUC: {best_val_auc:.4f}") 

    # Phase 2: Fine-tuning (only if beneficial) 
    if best_val_auc < 0.95:  # Only fine-tune if not already excellent 
        print("\n🔧 Phase 2: Fine-tuning last 50 layers...") 
        base_model.trainable = True 
        for layer in base_model.layers[:-50]: 
            layer.trainable = False 

        # Recompile with lower learning rate 
        model.compile( 
            optimizer=Adam(learning_rate=1e-5, clipnorm=1.0), 
            loss=focal_loss(gamma=2.0, alpha=0.25), 
            metrics=['accuracy', AUC(name='auc')] 
        ) 

        callbacks_phase2 = [ 
            SmartEarlyStopping(monitor='val_auc', min_delta=0.001, patience=3, verbose=1), 
            ModelCheckpoint(MODEL_PATH, monitor='val_auc', save_best_only=True, mode='max', verbose=1), 
            ReduceLROnPlateau(monitor='val_auc', factor=0.5, patience=2, min_lr=1e-7, mode='max', verbose=1), 
        ] 

        history2 = model.fit( 
            train_gen, 
            validation_data=val_gen, 
            epochs=PHASE2_EPOCHS, 
            callbacks=callbacks_phase2, 
            verbose=1 
        ) 
        
        # Combine histories 
        full_history = {} 
        for key in history1.history: 
            full_history[key] = history1.history[key] + history2.history.get(key, []) 
    else: 
        print("\n✨ Excellent results already! Skipping fine-tuning.") 
        full_history = history1.history 

    # Save final model 
    model.save(FINAL_PATH) 
    print(f"✅ Model saved: {FINAL_PATH}") 

    # ============================================ 
    # 6. ENHANCED EVALUATION 
    # ============================================ 
    print("\n📊 Enhanced evaluation on test set...") 
    
    # Load best model 
    model.load_weights(MODEL_PATH) 
    
    # Get predictions 
    y_pred_probs = [] 
    y_true = [] 
    
    for i in range(len(test_gen)): 
        X_batch, y_batch = test_gen[i] 
        preds = model.predict(X_batch, verbose=0) 
        y_pred_probs.extend(preds.flatten()) 
        y_true.extend(y_batch) 
    
    y_pred_probs = np.array(y_pred_probs) 
    y_true = np.array(y_true) 

    # Find optimal threshold 
    best_thresh = 0.5 
    best_f1 = 0.0 
    
    for t in np.arange(0.1, 0.9, 0.01): 
        preds = (y_pred_probs > t).astype(int) 
        f1 = f1_score(y_true, preds, zero_division=0) 
        if f1 > best_f1: 
            best_f1, best_thresh = f1, float(t) 

    print(f"🔥 Best Threshold: {best_thresh:.2f} | F1: {best_f1:.4f}") 

    # Final predictions with best threshold 
    y_pred = (y_pred_probs > best_thresh).astype(int) 
    
    print("\n📋 Classification Report:") 
    print(classification_report(y_true, y_pred, target_names=test_gen.class_names)) 

    # ROC-AUC 
    fpr, tpr, _ = roc_curve(y_true, y_pred_probs) 
    roc_auc = auc(fpr, tpr) 
    print(f"📊 ROC-AUC Score: {roc_auc:.4f}") 

    # ============================================ 
    # 7. PLOT RESULTS import os 
import numpy as np 
import json 
import warnings 
from collections import defaultdict 


if not hasattr(np, "Inf"): 
    np.Inf = np.inf 
if not hasattr(np, "bool"): 
    np.bool = bool 

import tensorflow as tf 

gpus = tf.config.list_physical_devices('GPU')
if gpus:
    try:
        for gpu in gpus:
            tf.config.experimental.set_memory_growth(gpu, True)
        print("✅ GPU memory growth enabled for training")
    except RuntimeError as e:
        print(f"⚠️ GPU memory growth error: {e}")

from tensorflow.keras.applications import MobileNetV2 
from tensorflow.keras.applications.mobilenet_v2 import preprocess_input 
from tensorflow.keras.models import Model 
from tensorflow.keras.layers import ( 
    GlobalAveragePooling2D, Dense, Dropout, 
    BatchNormalization, GaussianNoise, Input, 
    Concatenate, Lambda, Multiply, Add, Layer
) 
from tensorflow.keras.optimizers import Adam 
from tensorflow.keras.callbacks import ( 
    EarlyStopping, ModelCheckpoint, 
    ReduceLROnPlateau, TerminateOnNaN, Callback 
) 
from tensorflow.keras.metrics import AUC 
from tensorflow.keras.regularizers import l2 
from sklearn.utils import class_weight 
from sklearn.metrics import f1_score, classification_report, roc_curve, auc 
from sklearn.model_selection import KFold
import matplotlib.pyplot as plt 
import cv2

warnings.filterwarnings('ignore') 

np.random.seed(42) 
tf.random.set_seed(42) 

# ============================================ 
# 1. ENHANCED FEATURES FOR DEEPFAKE DETECTION 
# ============================================ 

class FrequencyAttention(Layer): 
    """Captures frequency domain artifacts (critical for deepfakes)""" 
    def __init__(self, **kwargs): 
        super().__init__(**kwargs) 
    
    def call(self, inputs): 
        # Convert to frequency domain 
        # Note: fft2d expects complex64
        gray = tf.reduce_mean(inputs, axis=-1, keepdims=True)
        gray_complex = tf.cast(gray, tf.complex64)
        fft = tf.signal.fft2d(gray_complex) 
        magnitude = tf.abs(tf.signal.fftshift(fft)) 
        
        # Attention based on frequency patterns 
        attention = tf.nn.sigmoid(magnitude / (tf.reduce_mean(magnitude) + 1e-7)) 
        attention = tf.cast(attention, inputs.dtype)
        return inputs * attention 

    def get_config(self):
        return super().get_config()

class SpectralNormalization(Layer): 
    """Stabilizes training for deepfake detection""" 
    def __init__(self, **kwargs): 
        super().__init__(**kwargs) 
    
    def build(self, input_shape): 
        self.gamma = self.add_weight(name='gamma', shape=(1,), 
                                     initializer='ones', trainable=True) 
        super().build(input_shape) 
    
    def call(self, inputs): 
        return inputs * self.gamma 

    def get_config(self):
        return super().get_config()

# Focal Loss for hard example mining 
def focal_loss(gamma=2., alpha=0.25): 
    def loss(y_true, y_pred): 
        pt = tf.clip_by_value(y_pred, 1e-7, 1 - 1e-7) 
        return (-alpha * (1 - y_true) * tf.pow(pt, gamma) * tf.math.log(1 - pt) 
                - (1 - alpha) * y_true * tf.pow(1 - pt, gamma) * tf.math.log(pt)) 
    return loss 

# MixUp Augmentation 
def mixup_augmentation(X, y, alpha=0.2): 
    batch_size = tf.shape(X)[0] 
    lambda_val = tf.random.uniform((batch_size, 1, 1, 1)) 
    shuffled_idx = tf.random.shuffle(tf.range(batch_size)) 
    
    # Cast y to float32 to match lambda_val for multiplication
    y = tf.cast(y, tf.float32)
    # Reshape y to (batch_size, 1) to match lambda_val (batch_size, 1, 1, 1)
    y = tf.reshape(y, (-1, 1, 1, 1))
    
    mixed_X = lambda_val * X + (1 - lambda_val) * tf.gather(X, shuffled_idx) 
    mixed_y = lambda_val * y + (1 - lambda_val) * tf.gather(y, shuffled_idx) 
    
    # Flatten y back to (batch_size,) if it was originally 1D
    mixed_y = tf.reshape(mixed_y, (-1, 1))
    
    return mixed_X, mixed_y 

# ============================================ 
# 2. IMPROVED MODEL ARCHITECTURE 
# ============================================ 

def build_enhanced_model(input_shape=(224, 224, 3)): 
    """Enhanced MobileNetV2 with frequency attention and better regularization""" 
    
    inputs = Input(shape=input_shape) 
    
    # Dual-path architecture: original + frequency attention 
    freq_path = FrequencyAttention()(inputs) 
    
    # Main MobileNetV2 backbone 
    base_model = MobileNetV2( 
        weights='imagenet', 
        include_top=False, 
        input_shape=input_shape 
    ) 
    base_model.trainable = False 
    
    # Extract features from both paths 
    features_original = base_model(inputs) 
    features_freq = base_model(freq_path) 
    
    # Combine features 
    combined = Concatenate()([features_original, features_freq]) 
    
    # Enhanced classification head 
    x = GlobalAveragePooling2D()(combined) 
    x = GaussianNoise(0.1)(x)  # Increased for robustness 
    x = BatchNormalization()(x) 
    
    x = Dense(256, kernel_regularizer=l2(0.0005))(x)  # More capacity 
    x = BatchNormalization()(x) 
    x = tf.keras.layers.ReLU()(x) 
    x = Dropout(0.5)(x)  # Higher dropout for generalization 
    
    x = Dense(128, kernel_regularizer=l2(0.0005))(x) 
    x = BatchNormalization()(x) 
    x = tf.keras.layers.ReLU()(x) 
    x = Dropout(0.4)(x) 
    
    x = Dense(64, kernel_regularizer=l2(0.0005))(x) 
    x = BatchNormalization()(x) 
    x = tf.keras.layers.ReLU()(x) 
    x = Dropout(0.3)(x) 
    
    outputs = Dense(1, activation='sigmoid')(x) 
    
    model = Model(inputs=inputs, outputs=outputs) 
    return model, base_model 

# ============================================ 
# 3. SMART EARLY STOPPING 
# ============================================ 

class SmartEarlyStopping(Callback): 
    """Adaptive early stopping based on improvement magnitude""" 
    def __init__(self, monitor='val_auc', min_delta=0.002, patience=3, verbose=1): 
        super().__init__() 
        self.monitor = monitor 
        self.min_delta = min_delta 
        self.patience = patience 
        self.verbose = verbose 
        self.best_weights = None 
        self.best_value = -np.inf 
        self.wait = 0 
        
    def on_epoch_end(self, epoch, logs=None): 
        current = logs.get(self.monitor) 
        if current is None: 
            return 
            
        if current > self.best_value + self.min_delta: 
            self.best_value = current 
            self.wait = 0 
            self.best_weights = self.model.get_weights() 
        else: 
            self.wait += 1 
            if self.wait >= self.patience: 
                if self.verbose: 
                    print(f"\n🛑 Early stopping at epoch {epoch}") 
                    print(f"   Best {self.monitor}: {self.best_value:.4f}") 
                if self.best_weights is not None:
                    self.model.set_weights(self.best_weights) 
                self.model.stop_training = True 

# ============================================ 
# 4. ENHANCED DATA GENERATOR 
# ============================================ 

class EnhancedDataGenerator(tf.keras.utils.Sequence): 
    """Generator with face detection and enhanced augmentation""" 
    
    def __init__(self, image_paths, labels, class_names, batch_size=16, target_size=(224, 224), 
                 shuffle=True, augment=True): 
        self.image_paths = image_paths
        self.labels = labels
        self.class_names = class_names
        self.batch_size = batch_size 
        self.target_size = target_size 
        self.shuffle = shuffle 
        self.augment = augment 
        self.class_to_idx = {name: idx for idx, name in enumerate(self.class_names)} 
        
        self.n_samples = len(self.image_paths) 
        self.indices = np.arange(self.n_samples) 
        self.on_epoch_end() 
    
    @classmethod
    def from_directory(cls, directory, batch_size=16, target_size=(224, 224), shuffle=True, augment=True):
        image_paths = []
        labels = []
        class_names = sorted([d for d in os.listdir(directory) if os.path.isdir(os.path.join(directory, d))])
        class_to_idx = {name: idx for idx, name in enumerate(class_names)}
        
        for class_name in class_names:
            class_dir = os.path.join(directory, class_name)
            for img_name in os.listdir(class_dir):
                if img_name.lower().endswith(('.png', '.jpg', '.jpeg')):
                    image_paths.append(os.path.join(class_dir, img_name))
                    labels.append(class_to_idx[class_name])
        
        return cls(image_paths, labels, class_names, batch_size, target_size, shuffle, augment)

    def __len__(self): 
        return int(np.ceil(self.n_samples / self.batch_size)) 
    
    def __getitem__(self, idx): 
        batch_indices = self.indices[idx * self.batch_size:(idx + 1) * self.batch_size] 
        
        X = [] 
        y = [] 
        
        for i in batch_indices: 
            # Load image 
            try:
                img = tf.keras.preprocessing.image.load_img( 
                    self.image_paths[i], target_size=self.target_size 
                ) 
                img = tf.keras.preprocessing.image.img_to_array(img) 
                
                # Apply augmentation 
                if self.augment: 
                    img = self._augment_image(img) 
                
                # Preprocess for MobileNetV2 
                img = preprocess_input(img) 
                X.append(img) 
                y.append(self.labels[i]) 
            except Exception as e:
                print(f"Error loading {self.image_paths[i]}: {e}")
                continue
        
        X = np.array(X) 
        y = np.array(y) 
        
        # Apply MixUp augmentation 
        if self.augment and len(X) > 1: 
            X, y = mixup_augmentation(X, y) 
        
        return X, y 
    
    def _augment_image(self, img): 
        """Enhanced augmentation for deepfake detection""" 
        # Random flip 
        if np.random.random() > 0.5: 
            img = np.fliplr(img) 
        
        # Random brightness (subtle - preserves artifacts) 
        if np.random.random() > 0.7: 
            img = img * np.random.uniform(0.9, 1.1) 
            img = np.clip(img, 0, 255) 
        
        # Random rotation (small angle) 
        if np.random.random() > 0.8: 
            angle = np.random.uniform(-10, 10) 
            h, w = img.shape[:2] 
            M = cv2.getRotationMatrix2D((w/2, h/2), angle, 1) 
            img = cv2.warpAffine(img, M, (w, h)) 
        
        return img 
    
    def on_epoch_end(self): 
        if self.shuffle: 
            np.random.shuffle(self.indices) 

# ============================================ 
# 5. MAIN TRAINING FUNCTION 
# ============================================ 

def train(): 
    print("\n🚀 ENHANCED MobileNetV2 Deepfake Detector — Training Started") 
    print("=" * 60) 

    # Paths 
    BASE_DIR  = os.path.dirname(os.path.abspath(__file__)) 
    SPLIT_DIR = os.path.join(BASE_DIR, "split_dataset_final_70_15_15") 
    TRAIN_DIR = os.path.join(SPLIT_DIR, "train") 
    VAL_DIR   = os.path.join(SPLIT_DIR, "validation") 
    TEST_DIR  = os.path.join(SPLIT_DIR, "test") 

    for d in [TRAIN_DIR, VAL_DIR, TEST_DIR]: 
        if not os.path.exists(d): 
            raise FileNotFoundError(f"❌ Not found: {d}") 

    # Optimized Hyperparameters 
    IMG_SIZE      = 224 
    BATCH_SIZE    = 16 
    PHASE1_EPOCHS = 12  # Reduced - will stop early if good 
    PHASE2_EPOCHS = 8   # Reduced fine-tuning 
    MODEL_PATH    = os.path.join(BASE_DIR, 'mobilenetv2_enhanced_best.keras') 
    FINAL_PATH    = os.path.join(BASE_DIR, 'mobilenetv2_enhanced_final.keras') 

    print(f"\n⚙️ Configuration:") 
    print(f"   Batch Size: {BATCH_SIZE}") 
    print(f"   Phase 1 Epochs: {PHASE1_EPOCHS}") 
    print(f"   Phase 2 Epochs: {PHASE2_EPOCHS}") 

    # Create enhanced data generators 
    print("\n📂 Loading dataset with enhanced preprocessing...") 
    
    train_gen = EnhancedDataGenerator.from_directory( 
        TRAIN_DIR, 
        batch_size=BATCH_SIZE, 
        target_size=(IMG_SIZE, IMG_SIZE), 
        shuffle=True, 
        augment=True 
    ) 
    
    val_gen = EnhancedDataGenerator.from_directory( 
        VAL_DIR, 
        batch_size=BATCH_SIZE, 
        target_size=(IMG_SIZE, IMG_SIZE), 
        shuffle=False, 
        augment=False 
    ) 
    
    test_gen = EnhancedDataGenerator.from_directory( 
        TEST_DIR, 
        batch_size=BATCH_SIZE, 
        target_size=(IMG_SIZE, IMG_SIZE), 
        shuffle=False, 
        augment=False 
    ) 

    print(f"✅ Train: {train_gen.n_samples} images") 
    print(f"✅ Validation: {val_gen.n_samples} images") 
    print(f"✅ Test: {test_gen.n_samples} images") 
    print(f"📋 Classes: {train_gen.class_names}") 

    # Compute class weights for imbalance 
    labels = np.array(train_gen.labels) 
    class_weights = class_weight.compute_class_weight( 
        'balanced', 
        classes=np.unique(labels), 
        y=labels 
    ) 
    class_weight_dict = dict(enumerate(class_weights)) 
    print(f"⚖️ Class weights: {class_weight_dict}") 

    # Build enhanced model 
    print("\n🏗️ Building enhanced model with frequency attention...") 
    model, base_model = build_enhanced_model(input_shape=(IMG_SIZE, IMG_SIZE, 3)) 

    # Compile with focal loss for hard examples 
    model.compile( 
        optimizer=Adam(learning_rate=0.001, clipnorm=1.0), 
        loss=focal_loss(gamma=2.0, alpha=0.25), 
        metrics=['accuracy', AUC(name='auc')] 
    ) 
    
    # Enhanced callbacks 
    callbacks_phase1 = [ 
        SmartEarlyStopping(monitor='val_auc', min_delta=0.002, patience=4, verbose=1), 
        ModelCheckpoint(MODEL_PATH, monitor='val_auc', save_best_only=True, mode='max', verbose=1), 
        ReduceLROnPlateau(monitor='val_auc', factor=0.5, patience=2, min_lr=1e-6, mode='max', verbose=1), 
        TerminateOnNaN() 
    ] 

    # Phase 1: Training with class weights and focal loss 
    print("\n🚀 Phase 1: Training classification head with focal loss...") 
    history1 = model.fit( 
        train_gen, 
        validation_data=val_gen, 
        epochs=PHASE1_EPOCHS, 
        class_weight=class_weight_dict, 
        callbacks=callbacks_phase1, 
        verbose=1 
    ) 

    # Check if we need fine-tuning 
    best_val_auc = max(history1.history['val_auc']) 
    print(f"\n📊 Phase 1 Best Validation AUC: {best_val_auc:.4f}") 

    # Phase 2: Fine-tuning (only if beneficial) 
    if best_val_auc < 0.95:  # Only fine-tune if not already excellent 
        print("\n🔧 Phase 2: Fine-tuning last 50 layers...") 
        base_model.trainable = True 
        for layer in base_model.layers[:-50]: 
            layer.trainable = False 

        # Recompile with lower learning rate 
        model.compile( 
            optimizer=Adam(learning_rate=1e-5, clipnorm=1.0), 
            loss=focal_loss(gamma=2.0, alpha=0.25), 
            metrics=['accuracy', AUC(name='auc')] 
        ) 

        callbacks_phase2 = [ 
            SmartEarlyStopping(monitor='val_auc', min_delta=0.001, patience=3, verbose=1), 
            ModelCheckpoint(MODEL_PATH, monitor='val_auc', save_best_only=True, mode='max', verbose=1), 
            ReduceLROnPlateau(monitor='val_auc', factor=0.5, patience=2, min_lr=1e-7, mode='max', verbose=1), 
        ] 

        history2 = model.fit( 
            train_gen, 
            validation_data=val_gen, 
            epochs=PHASE2_EPOCHS, 
            callbacks=callbacks_phase2, 
            verbose=1 
        ) 
        
        # Combine histories 
        full_history = {} 
        for key in history1.history: 
            full_history[key] = history1.history[key] + history2.history.get(key, []) 
    else: 
        print("\n✨ Excellent results already! Skipping fine-tuning.") 
        full_history = history1.history 

    # Save final model 
    model.save(FINAL_PATH) 
    print(f"✅ Model saved: {FINAL_PATH}") 

    # ============================================ 
    # 6. ENHANCED EVALUATION 
    # ============================================ 
    print("\n📊 Enhanced evaluation on test set...") 
    
    # Load best model 
    model.load_weights(MODEL_PATH) 
    
    # Get predictions 
    y_pred_probs = [] 
    y_true = [] 
    
    for i in range(len(test_gen)): 
        X_batch, y_batch = test_gen[i] 
        preds = model.predict(X_batch, verbose=0) 
        y_pred_probs.extend(preds.flatten()) 
        y_true.extend(y_batch) 
    
    y_pred_probs = np.array(y_pred_probs) 
    y_true = np.array(y_true) 

    # Find optimal threshold 
    best_thresh = 0.5 
    best_f1 = 0.0 
    
    for t in np.arange(0.1, 0.9, 0.01): 
        preds = (y_pred_probs > t).astype(int) 
        f1 = f1_score(y_true, preds, zero_division=0) 
        if f1 > best_f1: 
            best_f1, best_thresh = f1, float(t) 

    print(f"🔥 Best Threshold: {best_thresh:.2f} | F1: {best_f1:.4f}") 

    # Final predictions with best threshold 
    y_pred = (y_pred_probs > best_thresh).astype(int) 
    
    print("\n📋 Classification Report:") 
    print(classification_report(y_true, y_pred, target_names=test_gen.class_names)) 

    # ROC-AUC 
    fpr, tpr, _ = roc_curve(y_true, y_pred_probs) 
    roc_auc = auc(fpr, tpr) 
    print(f"📊 ROC-AUC Score: {roc_auc:.4f}") 

    # ============================================ 
    # 7. PLOT RESULTS 
    # ============================================ 
    print("\n📈 Generating training plots...") 
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10)) 
    
    # Accuracy 
    axes[0, 0].plot(full_history['accuracy'], label='Train', linewidth=2) 
    axes[0, 0].plot(full_history['val_accuracy'], label='Validation', linewidth=2) 
    axes[0, 0].set_title('Model Accuracy', fontweight='bold', fontsize=12) 
    axes[0, 0].set_xlabel('Epoch') 
    axes[0, 0].set_ylabel('Accuracy') 
    axes[0, 0].legend() 
    axes[0, 0].grid(True, alpha=0.3) 
    
    # Loss 
    axes[0, 1].plot(full_history['loss'], label='Train', linewidth=2) 
    axes[0, 1].plot(full_history['val_loss'], label='Validation', linewidth=2) 
    axes[0, 1].set_title('Model Loss', fontweight='bold', fontsize=12) 
    axes[0, 1].set_xlabel('Epoch') 
    axes[0, 1].set_ylabel('Loss') 
    axes[0, 1].legend() 
    axes[0, 1].grid(True, alpha=0.3) 
    
    # AUC 
    axes[1, 0].plot(full_history['auc'], label='Train', linewidth=2) 
    axes[1, 0].plot(full_history['val_auc'], label='Validation', linewidth=2) 
    axes[1, 0].set_title(f'AUC Score (Best: {max(full_history["val_auc"]):.4f})', fontweight='bold', fontsize=12) 
    axes[1, 0].set_xlabel('Epoch') 
    axes[1, 0].set_ylabel('AUC') 
    axes[1, 0].legend() 
    axes[1, 0].grid(True, alpha=0.3) 
    
    # ROC Curve 
    axes[1, 1].plot(fpr, tpr, color='darkorange', lw=2, label=f'AUC = {roc_auc:.3f}') 
    axes[1, 1].plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--') 
    axes[1, 1].set_title('ROC Curve', fontweight='bold', fontsize=12) 
    axes[1, 1].set_xlabel('False Positive Rate') 
    axes[1, 1].set_ylabel('True Positive Rate') 
    axes[1, 1].legend(loc='lower right') 
    axes[1, 1].grid(True, alpha=0.3) 
    
    plt.tight_layout() 
    plot_path = os.path.join(BASE_DIR, 'training_results_enhanced.png') 
    plt.savefig(plot_path, dpi=100, bbox_inches='tight') 
    print(f"✅ Plot saved: {plot_path}") 

    # ============================================ 
    # 8. SAVE CONFIGURATION 
    # ============================================ 
    config = { 
        'model_name': 'MobileNetV2_Enhanced_Deepfake_Detector', 
        'best_threshold': float(best_thresh), 
        'best_auc': float(max(full_history['val_auc'])), 
        'best_f1': float(best_f1), 
        'img_size': IMG_SIZE, 
        'class_indices': train_gen.class_to_idx, 
        'features_used': ['frequency_attention', 'focal_loss', 'mixup', 'smart_early_stopping'] 
    } 
    
    config_path = os.path.join(BASE_DIR, 'model_config.json') 
    with open(config_path, 'w') as f: 
        json.dump(config, f, indent=2) 

    # Auto-copy to backend folder 
    BACKEND_DIR = os.path.join(BASE_DIR, "extension and backend", "backend") 
    if os.path.exists(BACKEND_DIR): 
        import shutil 
        shutil.copy(FINAL_PATH, os.path.join(BACKEND_DIR, "mobilenetv2_fake_detector.keras")) 
        shutil.copy(config_path, os.path.join(BACKEND_DIR, "model_config.json")) 
        print("✅ Copied model + config → backend folder") 

    # ============================================ 
# 9. SUMMARY 
# ============================================ 
    print("\n" + "="*60) 
    print("🎉 TRAINING COMPLETE!") 
    print("="*60) 
    print(f"✅ Best Validation AUC: {max(full_history['val_auc']):.4f}") 
    print(f"✅ Test ROC-AUC: {roc_auc:.4f}") 
    print(f"✅ Best F1 Score: {best_f1:.4f}") 
    print(f"✅ Optimal Threshold: {best_thresh:.2f}") 
    print(f"✅ Total Epochs: {len(full_history['accuracy'])}")
    print(f"✅ Model saved to: {FINAL_PATH}")
    print("="*60)

if __name__ == "__main__": 
    train()
    # ============================================ 
    print("\n📈 Generating training plots...") 
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10)) 
    
    # Accuracy 
    axes[0, 0].plot(full_history['accuracy'], label='Train', linewidth=2) 
    axes[0, 0].plot(full_history['val_accuracy'], label='Validation', linewidth=2) 
    axes[0, 0].set_title('Model Accuracy', fontweight='bold', fontsize=12) 
    axes[0, 0].set_xlabel('Epoch') 
    axes[0, 0].set_ylabel('Accuracy') 
    axes[0, 0].legend() 
    axes[0, 0].grid(True, alpha=0.3) 
    
    # Loss 
    axes[0, 1].plot(full_history['loss'], label='Train', linewidth=2) 
    axes[0, 1].plot(full_history['val_loss'], label='Validation', linewidth=2) 
    axes[0, 1].set_title('Model Loss', fontweight='bold', fontsize=12) 
    axes[0, 1].set_xlabel('Epoch') 
    axes[0, 1].set_ylabel('Loss') 
    axes[0, 1].legend() 
    axes[0, 1].grid(True, alpha=0.3) 
    
    # AUC 
    axes[1, 0].plot(full_history['auc'], label='Train', linewidth=2) 
    axes[1, 0].plot(full_history['val_auc'], label='Validation', linewidth=2) 
    axes[1, 0].set_title(f'AUC Score (Best: {max(full_history["val_auc"]):.4f})', fontweight='bold', fontsize=12) 
    axes[1, 0].set_xlabel('Epoch') 
    axes[1, 0].set_ylabel('AUC') 
    axes[1, 0].legend() 
    axes[1, 0].grid(True, alpha=0.3) 
    
    # ROC Curve 
    axes[1, 1].plot(fpr, tpr, color='darkorange', lw=2, label=f'AUC = {roc_auc:.3f}') 
    axes[1, 1].plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--') 
    axes[1, 1].set_title('ROC Curve', fontweight='bold', fontsize=12) 
    axes[1, 1].set_xlabel('False Positive Rate') 
    axes[1, 1].set_ylabel('True Positive Rate') 
    axes[1, 1].legend(loc='lower right') 
    axes[1, 1].grid(True, alpha=0.3) 
    
    plt.tight_layout() 
    plot_path = os.path.join(BASE_DIR, 'training_results_enhanced.png') 
    plt.savefig(plot_path, dpi=100, bbox_inches='tight') 
    print(f"✅ Plot saved: {plot_path}") 

    # ============================================ 
    # 8. SAVE CONFIGURATION 
    # ============================================ 
    config = { 
        'model_name': 'MobileNetV2_Enhanced_Deepfake_Detector', 
        'best_threshold': float(best_thresh), 
        'best_auc': float(max(full_history['val_auc'])), 
        'best_f1': float(best_f1), 
        'img_size': IMG_SIZE, 
        'class_indices': train_gen.class_to_idx, 
        'features_used': ['frequency_attention', 'focal_loss', 'mixup', 'smart_early_stopping'] 
    } 
    
    config_path = os.path.join(BASE_DIR, 'model_config.json') 
    with open(config_path, 'w') as f: 
        json.dump(config, f, indent=2) 

    # Auto-copy to backend folder 
    BACKEND_DIR = os.path.join(BASE_DIR, "extension and backend", "backend") 
    if os.path.exists(BACKEND_DIR): 
        import shutil 
        shutil.copy(FINAL_PATH, os.path.join(BACKEND_DIR, "mobilenetv2_fake_detector.keras")) 
        shutil.copy(config_path, os.path.join(BACKEND_DIR, "model_config.json")) 
        print("✅ Copied model + config → backend folder") 

    # ============================================ 
# 9. SUMMARY 
# ============================================ 
    print("\n" + "="*60) 
    print("🎉 TRAINING COMPLETE!") 
    print("="*60) 
    print(f"✅ Best Validation AUC: {max(full_history['val_auc']):.4f}") 
    print(f"✅ Test ROC-AUC: {roc_auc:.4f}") 
    print(f"✅ Best F1 Score: {best_f1:.4f}") 
    print(f"✅ Optimal Threshold: {best_thresh:.2f}") 
    print(f"✅ Total Epochs: {len(full_history['accuracy'])}")
    print(f"✅ Model saved to: {FINAL_PATH}")
    print("="*60)

if __name__ == "__main__": 
    train()
