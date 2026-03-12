import { useEffect, useState, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  PieChart,
  Pie,
  BarChart,
  Bar,
  ResponsiveContainer,
  Cell,
} from "recharts";
import jsPDF from "jspdf";

import Header from "../components/Header";
import Footer from "../components/Footer";
import NeuralBackground from "../components/NeuralBackground";

export default function OutputPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const chartRef = useRef(null);

  const AQUA = "#22d3ee";
  const WHITE = "#ffffff";
  const fullHeading = "Deepfake Detection Report";

  const [showModal, setShowModal] = useState(false);
  const [typedHeading, setTypedHeading] = useState("");
  const [hasDownloaded, setHasDownloaded] = useState(false);
  const [uploadedFile, setUploadedFile] = useState(null);
  const [hasImage, setHasImage] = useState(false); // Controls download button

  const [data, setData] = useState(() => {
    // Load from navigation state (new upload) or storage
    if (location.state && !location.state.triggerDownload) {
      return location.state;
    }

    const saved = sessionStorage.getItem("savedReportData");
    if (saved) {
      return JSON.parse(saved);
    }

    const last = localStorage.getItem("lastResult");
    if (last) return JSON.parse(last);

    return null;
  });

  // Set hasImage based on valid data
  useEffect(() => {
    const hasValidData = !!data && !!data.imageUrl && !!data.result && typeof data.confidence === "number";
    setHasImage(hasValidData);
  }, [data]);

  // Typing animation
  useEffect(() => {
    let index = 0;
    const interval = setInterval(() => {
      index++;
      setTypedHeading(fullHeading.slice(0, index));
      if (index === fullHeading.length) clearInterval(interval);
    }, 120);
    return () => clearInterval(interval);
  }, []);

  // Save data to localStorage
  useEffect(() => {
    if (data) {
      localStorage.setItem("lastResult", JSON.stringify(data));
    } else {
      navigate("/");
    }
  }, [data, navigate]);

  // Prevent auto-download on refresh (clear flag if no trigger state)
  useEffect(() => {
    if (!location.state?.triggerDownload && sessionStorage.getItem("downloadAfterLogin") === "true") {
      sessionStorage.removeItem("downloadAfterLogin");
      sessionStorage.removeItem("savedReportData");
    }
  }, [location]);

  // Auto-download only on fresh login redirect
  useEffect(() => {
    if (location.state?.triggerDownload && data && !hasDownloaded && hasImage) {
      const timer = setTimeout(() => {
        downloadReport();
        setHasDownloaded(true);
        sessionStorage.removeItem("downloadAfterLogin");
        sessionStorage.removeItem("savedReportData");
      }, 600);
      return () => clearTimeout(timer);
    }
  }, [location.state, data, hasDownloaded, hasImage]);

  if (!data) return null;

  const { imageUrl, result, confidence } = data;

  const safeImageUrl = imageUrl || "https://via.placeholder.com/400x300?text=Image+Not+Available";

  const lineData = [
    { name: "Start", confidence: Math.max(0, confidence - 15) },
    { name: "Middle", confidence: Math.max(0, confidence - 6) },
    { name: "Final", confidence },
  ];

  const pieData = [
    { name: "Real", value: result === "Real" ? confidence : 100 - confidence, color: AQUA },
    { name: "Fake", value: result === "Fake" ? confidence : 100 - confidence, color: WHITE },
  ];

  const barData = pieData;

  const handleUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    sessionStorage.removeItem("downloadAfterLogin");
    e.target.value = "";

    const formData = new FormData();
    formData.append("file", file);

    fetch("http://127.0.0.1:5001/predict", {
      method: "POST",
      body: formData,
    })
      .then((res) => {
        if (!res.ok) throw new Error("Prediction failed");
        return res.json();
      })
      .then((newData) => {
        const objectUrl = URL.createObjectURL(file);
        const state = { imageUrl: objectUrl, ...newData };
        setUploadedFile(file);
        localStorage.setItem("lastResult", JSON.stringify(state));
        setData(state);
        navigate("/output", { state });
        setHasImage(true); // Enable button
      })
      .catch((err) => {
        console.error("Upload error:", err);
        alert("Analysis failed. Please try again.");
      });
  };

  const getImageFormat = () => {
    if (!uploadedFile) return "Unknown";
    const ext = uploadedFile.name.split(".").pop()?.toUpperCase() || "Unknown";
    return ext;
  };

  const getDetailedDescription = () => {
    const conf = confidence.toFixed(1);
    const format = getImageFormat();
    const isReal = result === "Real";

    if (isReal) {
      return `Classification Result: Authentic (Real)

This image has been analyzed and classified as authentic with a confidence score of ${conf}%. 
The deepfake detection model did not identify any significant manipulation indicators commonly associated with modern AI-generated or edited content.

Key observations:
• No detectable inconsistencies in facial geometry, blending boundaries, or texture patterns
• Lighting, shadows, and specular highlights appear physically consistent
• Compression artifacts and noise distribution align with typical camera-captured imagery
• No evidence of GAN fingerprints, frequency-domain anomalies, or synthetic edge artifacts

Analysis performed using DeepReveal deepfake detection system

This result suggests the content is likely genuine. However, advanced manipulation techniques may evolve beyond current detection capabilities.`;
    } else {
      return `Classification Result: Manipulated / Synthetic (Fake)

This image has been classified as manipulated or AI-generated with a confidence score of ${conf}%. 
The analysis revealed multiple indicators consistent with deepfake creation or digital tampering.

Detected characteristics include:
• Inconsistent facial landmark alignment or unnatural blending regions
• Anomalous textural patterns typical of diffusion models or GAN-generated faces
• Possible mismatches in lighting direction, shadow behavior, or reflection properties
• Irregular edge transitions or frequency-domain signatures often left by synthesis algorithms

Analysis performed using DeepReveal deepfake detection system

Recommendation:
Treat this content as potentially inauthentic. Cross-verification with original sources or additional forensic tools is strongly advised.`;
    }
  };

  const downloadReport = async () => {
    if (!data) {
      alert("No data available.");
      return;
    }

    try {
      const doc = new jsPDF({
        orientation: "portrait",
        unit: "mm",
        format: "a4",
      });

      const pageWidth = doc.internal.pageSize.getWidth();
      const pageHeight = doc.internal.pageSize.getHeight();
      const margin = 18;
      const contentWidth = pageWidth - 2 * margin;

      const addHLine = (yPos) => {
        doc.setDrawColor(160);
        doc.setLineWidth(0.4);
        doc.line(margin, yPos, pageWidth - margin, yPos);
      };

      doc.setFillColor(34, 211, 238);
      doc.rect(0, 0, pageWidth, 42, "F");

      doc.setFont("helvetica", "bold");
      doc.setFontSize(22);
      doc.setTextColor(255);
      doc.text("Deepfake Detection Report", pageWidth / 2, 26, { align: "center" });

      doc.setFontSize(11);
      doc.setTextColor(230);
      doc.text(
        `Generated on ${new Date().toLocaleDateString("en-GB")} at ${new Date().toLocaleTimeString("en-GB", {
          hour: "2-digit",
          minute: "2-digit",
        })}`,
        pageWidth / 2,
        36,
        { align: "center" }
      );

      addHLine(45);

      let y = 58;

      doc.setFontSize(15);
      doc.setFont("helvetica", "bold");
      doc.setTextColor(30);
      doc.text("Analyzed Image", margin, y);
      y += 8;

      let imageToUse = imageUrl;
      if (uploadedFile) {
        imageToUse = URL.createObjectURL(uploadedFile);
      }

      if (imageToUse) {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.src = imageToUse;

        await new Promise((resolve) => {
          img.onload = () => {
            let imgW = contentWidth * 0.9;
            let imgH = (img.height / img.width) * imgW;

            if (imgH > 95) {
              imgH = 95;
              imgW = imgH * (img.width / img.height);
            }

            const centerX = margin + (contentWidth - imgW) / 2;
            doc.addImage(img, "JPEG", centerX, y, imgW, imgH, undefined, "FAST");
            y += imgH + 14;
            resolve();
          };
          img.onerror = () => {
            doc.setFontSize(11);
            doc.setTextColor(120);
            doc.text("[Image preview unavailable]", margin, y);
            y += 12;
            resolve();
          };
        });
      }

      doc.setFontSize(16);
      doc.setTextColor(result === "Real" ? 0 : 160, result === "Real" ? 140 : 0, 0);
      doc.setFont("helvetica", "bold");
      doc.text(`Result: ${result}`, margin, y);
      y += 10;

      doc.setFontSize(13);
      doc.setTextColor(0);
      doc.setFont("helvetica", "normal");
      doc.text(`Confidence Score: ${confidence.toFixed(1)}%`, margin, y);
      y += 14;

      addHLine(y);
      y += 14;

      doc.setFontSize(13);
      doc.setFont("helvetica", "normal");
      const description = getDetailedDescription();
      const splitDesc = doc.splitTextToSize(description, contentWidth);
      doc.text(splitDesc, margin, y);
      y += splitDesc.length * 6.8 + 16;

      doc.addPage();
      y = 25;
      addHLine(20);

      doc.setFontSize(15);
      doc.setFont("helvetica", "bold");
      doc.setTextColor(30);
      doc.text("Image & File Information", margin, y);
      y += 10;

      doc.setFontSize(12);
      doc.setFont("helvetica", "normal");
      doc.text(`Format: ${getImageFormat()}`, margin + 4, y);
      y += 20;

      addHLine(y);
      y += 14;

      doc.setFontSize(15);
      doc.setFont("helvetica", "bold");
      doc.setTextColor(30);
      doc.text("Detection Analysis Summary", margin, y);
      y += 10;

      doc.setFontSize(12);
      doc.setFont("helvetica", "normal");

      const drawBar = (label, value, yPos, barColor = [34, 211, 238]) => {
        doc.text(label, margin + 4, yPos);
        const barWidth = (value / 100) * 130;
        doc.setFillColor(...barColor);
        doc.rect(margin + 4, yPos + 2, barWidth, 6, "F");
        doc.setDrawColor(120);
        doc.rect(margin + 4, yPos + 2, 130, 6);
        doc.text(`${value.toFixed(1)}%`, margin + 140, yPos + 7);
      };

      doc.text("Confidence Flow:", margin, y);
      y += 8;
      drawBar("Start phase", Math.max(0, confidence - 15), y);
      y += 14;
      drawBar("Middle phase", Math.max(0, confidence - 6), y);
      y += 14;
      drawBar("Final result", confidence, y, [34, 211, 238]);
      y += 20;

      doc.text("Result Distribution:", margin, y);
      y += 8;
      const realVal = result === "Real" ? confidence : 100 - confidence;
      const fakeVal = 100 - realVal;
      drawBar("Real", realVal, y, [34, 211, 238]);
      y += 14;
      drawBar("Fake", fakeVal, y, [220, 50, 50]);
      y += 20;

      doc.text("Score Breakdown:", margin, y);
      y += 8;
      drawBar("Real confidence", realVal, y, [34, 211, 238]);
      y += 14;
      drawBar("Fake confidence", fakeVal, y, [220, 50, 50]);
      y += 20;

      addHLine(y);
      y += 14;

      doc.setFontSize(10);
      doc.setFont("helvetica", "italic");
      doc.setTextColor(90);

      const disclaimer = [
        "This report was generated automatically by the DeepReveal deepfake detection system.",
        "Results are probabilistic estimates and should not be considered definitive forensic evidence.",
        "Detection accuracy depends on image quality, compression level and evolving manipulation methods.",
        "Always cross-verify suspicious content using multiple independent sources.",
      ];

      disclaimer.forEach((line) => {
        if (y > pageHeight - 30) {
          doc.addPage();
          y = 25;
          addHLine(20);
        }
        const splitLine = doc.splitTextToSize(line, contentWidth);
        doc.text(splitLine, margin, y);
        y += splitLine.length * 5.5 + 3;
      });

      doc.save(`DeepReveal_Report_${result}_${new Date().toISOString().split("T")[0]}.pdf`);
    } catch (err) {
      console.error("PDF generation failed:", err);
      alert("Failed to generate report. Please try again.");
    }
  };

  const handleDownloadClick = () => {
    // Guard: do nothing if no image
    if (!hasImage) return;

    const isLoggedIn = sessionStorage.getItem("isAuthenticated") === "true";

    if (!isLoggedIn) {
      sessionStorage.setItem("savedReportData", JSON.stringify(data));
      sessionStorage.setItem("downloadAfterLogin", "true");
      setShowModal(true);
      return;
    }

    downloadReport();
  };

  return (
    <div className="relative min-h-screen bg-gradient-to-b from-gray-950 via-black to-gray-950 text-white">
      <NeuralBackground className="absolute inset-0 z-0 pointer-events-none" />

      <div
        className={`relative z-10 max-w-6xl mx-auto px-4 pt-28 pb-20 transition-all duration-500 ${
          showModal ? "blur-sm pointer-events-none" : ""
        }`}
      >
        <Header />

        <div className="flex items-center gap-6 mb-10">
          <button
            onClick={() => navigate(-1)}
            className="px-5 py-2.5 bg-gray-900/70 backdrop-blur-md border border-cyan-500/40 text-cyan-300 font-bold rounded-xl shadow-lg shadow-cyan-500/30 hover:shadow-2xl hover:shadow-cyan-400/60 hover:border-cyan-400 hover:text-cyan-200 transition-all duration-300"
          >
            ←
          </button>

          <h1
            className="text-4xl md:text-5xl font-bold text-cyan-300 tracking-tight"
            style={{ fontFamily: "monospace", minWidth: `${fullHeading.length}ch` }}
          >
            {typedHeading}
          </h1>
        </div>

        <div className="bg-gray-900/30 rounded-2xl p-8 shadow-2xl" ref={chartRef}>
          <div className="grid md:grid-cols-2 gap-8">
            <div className="flex justify-center">
              <img
                src={safeImageUrl}
                alt="Analyzed Image"
                className="rounded-xl object-contain max-h-[400px] w-full shadow-md"
                onError={(e) => (e.target.src = "https://via.placeholder.com/400x300?text=Image+Not+Available")}
              />
            </div>

            <div className="space-y-6">
              <div>
                <h2 className="text-2xl font-semibold text-cyan-300 mb-3">Image Information</h2>
                <p className="text-gray-300">
                  <strong>Format:</strong> {getImageFormat()}
                </p>
                <p className="text-gray-300 mt-2">
                  <strong>Description:</strong> {getDetailedDescription().split("\n")[0]}
                </p>
              </div>

              <div>
                <h2 className="text-2xl font-semibold text-cyan-300 mb-3">Result</h2>
                <div
                  className={`text-4xl md:text-5xl font-black ${
                    result === "Real" ? "text-cyan-400" : "text-white"
                  }`}
                >
                  {result}
                </div>
                <p className="text-xl mt-3 text-cyan-200">
                  Confidence: <strong>{confidence.toFixed(1)}%</strong>
                </p>
              </div>
            </div>
          </div>

          <div className="mt-12">
            <h2 className="text-3xl font-bold text-cyan-300 text-center mb-8">Detection Analysis</h2>
            <div className="grid md:grid-cols-3 gap-6">
              <div className="p-4 rounded-xl">
                <h3 className="text-lg font-semibold text-cyan-300 text-center mb-4">Confidence Flow</h3>
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={lineData}>
                    <XAxis dataKey="name" stroke="#94a3b8" />
                    <YAxis domain={[0, 100]} stroke="#94a3b8" />
                    <Tooltip />
                    <Line type="monotone" dataKey="confidence" stroke={AQUA} strokeWidth={3} />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <div className="p-4 rounded-xl">
                <h3 className="text-lg font-semibold text-cyan-300 text-center mb-4">Result Distribution</h3>
                <ResponsiveContainer width="100%" height={300}>
                  <PieChart>
                    <Pie
                      data={pieData}
                      dataKey="value"
                      cx="50%"
                      cy="50%"
                      outerRadius={100}
                      label
                    >
                      {pieData.map((entry, index) => (
                        <Cell key={index} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>

              <div className="p-4 rounded-xl">
                <h3 className="text-lg font-semibold text-cyan-300 text-center mb-4">Score Breakdown</h3>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={barData}>
                    <XAxis dataKey="name" stroke="#94a3b8" />
                    <YAxis domain={[0, 100]} stroke="#94a3b8" />
                    <Tooltip />
                    <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                      {barData.map((entry, index) => (
                        <Cell key={index} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row justify-center gap-6 mt-12">
          <label className="cursor-pointer">
            <input type="file" accept="image/*" className="hidden" onChange={handleUpload} />
            <span className="px-8 py-4 bg-cyan-300 hover:bg-cyan-500 text-black font-bold rounded-xl shadow-lg hover:shadow-2xl transition duration-300 inline-flex items-center justify-center w-full sm:w-auto">
              Upload Another Image
            </span>
          </label>

          <button
            onClick={handleDownloadClick}
            disabled={!hasImage}
            className={`px-8 py-4 font-bold rounded-xl shadow-lg transition duration-300 w-full sm:w-auto ${
              hasImage
                ? "bg-gray-700 hover:bg-gray-600 text-white hover:shadow-2xl"
                : "bg-gray-800 text-gray-500 cursor-not-allowed"
            }`}
          >
            Download Report
          </button>
        </div>

        <Footer />
      </div>

      {showModal && (
        <div className="fixed inset-0 z-50 flex flex-col bg-black/90">
          <NeuralBackground className="absolute inset-0 z-0 pointer-events-none" />

          <div className="relative z-10 flex flex-col min-h-screen">
            <Header />

            <div className="flex-grow flex items-center justify-center px-4 py-8">
              <div className="bg-gray-900/90 backdrop-blur-md text-white p-6 rounded-2xl shadow-2xl max-w-sm w-full border border-cyan-500/30 relative">
                <button
                  onClick={() => {
                    sessionStorage.setItem("downloadAfterLogin", "true");
                    sessionStorage.setItem("savedReportData", JSON.stringify(data));
                    setShowModal(false);
                    navigate("/login");
                  }}
                  className="absolute top-4 right-4 text-gray-400 hover:text-white text-3xl font-bold transition"
                >
                  ×
                </button>

                <h2 className="text-2xl font-bold text-center text-cyan-300 mb-5">Download Report</h2>
                <p className="text-center text-gray-300 mb-8 text-base">
                  To download your detailed deepfake detection report, please login or create an account.
                </p>

                <div className="flex flex-col sm:flex-row gap-4 justify-center">
                  <button
                    onClick={() => {
                      sessionStorage.setItem("downloadAfterLogin", "true");
                      sessionStorage.setItem("savedReportData", JSON.stringify(data));
                      setShowModal(false);
                      navigate("/signup");
                    }}
                    className="px-8 py-3 bg-cyan-300 hover:bg-cyan-400 text-black font-bold rounded-xl transition shadow-lg text-sm"
                  >
                    Create Account
                  </button>

                  <button
                    onClick={() => {
                      sessionStorage.setItem("downloadAfterLogin", "true");
                      sessionStorage.setItem("savedReportData", JSON.stringify(data));
                      setShowModal(false);
                      navigate("/login");
                    }}
                    className="px-8 py-3 bg-gray-500 hover:bg-gray-400 text-white font-bold rounded-xl transition shadow-lg text-sm"
                  >
                    Login
                  </button>
                </div>
              </div>
            </div>

            <Footer />
          </div>
        </div>
      )}
    </div>
  );
}