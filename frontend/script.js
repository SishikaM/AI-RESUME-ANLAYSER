/**
 * script.js
 * ---------
 * Frontend controller for ResumeAI:
 * - Handles drag-and-drop & browse PDF upload with client-side validation
 * - Sends resume + job description to Flask REST API (/api/analyse)
 * - Animates loading steps and ATS circular progress indicator
 * - Renders AI analysis dashboard and handles PDF report download
 */

document.addEventListener("DOMContentLoaded", () => {
  // Initialize Lucide icons safely if CDN loaded
  if (window.lucide) {
    window.lucide.createIcons();
  }

  // Maximum PDF file size (5 MB) matching backend limit
  const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024;
  const ATS_CIRCLE_CIRCUMFERENCE = 2 * Math.PI * 58; // r = 58 -> ~364.42

  // State
  let selectedFile = null;
  let lastAnalysisData = null;
  let lastAnalysedFilename = "resume.pdf";
  let loadingInterval = null;

  // DOM Elements
  const mobileMenuBtn = document.getElementById("mobileMenuBtn");
  const navLinks = document.getElementById("navLinks");

  const apiKeyAlert = document.getElementById("apiKeyAlert");
  const errorBanner = document.getElementById("errorBanner");
  const errorMessage = document.getElementById("errorMessage");

  const analyseForm = document.getElementById("analyseForm");
  const dropzone = document.getElementById("dropzone");
  const resumeInput = document.getElementById("resumeInput");
  const browseBtn = document.getElementById("browseBtn");
  const filePreview = document.getElementById("filePreview");
  const fileNameEl = document.getElementById("fileName");
  const fileSizeEl = document.getElementById("fileSize");
  const removeFileBtn = document.getElementById("removeFileBtn");

  const jobDescription = document.getElementById("jobDescription");
  const jdCharCount = document.getElementById("jdCharCount");
  const sampleJdBtn = document.getElementById("sampleJdBtn");
  const analyseBtn = document.getElementById("analyseBtn");

  const loadingPanel = document.getElementById("loadingPanel");
  const loadingStepText = document.getElementById("loadingStepText");
  const lStep1 = document.getElementById("lStep1");
  const lStep2 = document.getElementById("lStep2");
  const lStep3 = document.getElementById("lStep3");

  const dashboardSection = document.getElementById("dashboard-section");
  const dashFileName = document.getElementById("dashFileName");
  const downloadPdfBtn = document.getElementById("downloadPdfBtn");
  const analyseAnotherBtn = document.getElementById("analyseAnotherBtn");
  const clearResultsBtn = document.getElementById("clearResultsBtn");

  // Dashboard Result Elements
  const atsCircleBar = document.getElementById("atsCircleBar");
  const atsScoreValue = document.getElementById("atsScoreValue");
  const atsScoreBadge = document.getElementById("atsScoreBadge");
  const atsEvaluation = document.getElementById("atsEvaluation");

  const candidateName = document.getElementById("candidateName");
  const candidateEmail = document.getElementById("candidateEmail");
  const candidatePhone = document.getElementById("candidatePhone");
  const resumeSummary = document.getElementById("resumeSummary");

  const jobMatchPercent = document.getElementById("jobMatchPercent");
  const jobMatchBar = document.getElementById("jobMatchBar");
  const relevantExperience = document.getElementById("relevantExperience");
  const matchingKeywords = document.getElementById("matchingKeywords");
  const missingKeywords = document.getElementById("missingKeywords");

  const technicalSkills = document.getElementById("technicalSkills");
  const softSkills = document.getElementById("softSkills");
  const matchingSkills = document.getElementById("matchingSkills");
  const missingSkills = document.getElementById("missingSkills");

  const strengthsList = document.getElementById("strengthsList");
  const weaknessesList = document.getElementById("weaknessesList");
  const recommendationsList = document.getElementById("recommendationsList");

  // ================= NAVIGATION MENU =================
  mobileMenuBtn.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    mobileMenuBtn.setAttribute("aria-expanded", String(isOpen));
  });

  navLinks.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navLinks.classList.remove("open");
      mobileMenuBtn.setAttribute("aria-expanded", "false");
    });
  });

  // ================= BACKEND HEALTH CHECK =================
  async function checkBackendHealth() {
    try {
      const response = await fetch("/api/health");
      if (!response.ok) return;
      const data = await response.json();
      if (!data.api_key_configured) {
        apiKeyAlert.classList.remove("hidden");
      }
    } catch (_err) {
      // Ignore silent health check failure when static previewing
    }
  }
  checkBackendHealth();

  // ================= HELPERS =================
  function showError(message) {
    errorMessage.textContent = message;
    errorBanner.classList.remove("hidden");
  }

  function hideError() {
    errorBanner.classList.add("hidden");
    errorMessage.textContent = "";
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function validateSelectedFile(file) {
    if (!file) return false;

    const isPdfMime = file.type === "application/pdf";
    const isPdfExt = file.name.toLowerCase().endsWith(".pdf");
    if (!isPdfMime && !isPdfExt) {
      showError("Invalid file type. Please upload a PDF (.pdf) file only.");
      return false;
    }

    if (file.size === 0) {
      showError("The selected PDF file is empty.");
      return false;
    }

    if (file.size > MAX_FILE_SIZE_BYTES) {
      showError("File is too large. Maximum allowed PDF size is 5 MB.");
      return false;
    }

    return true;
  }

  function setUploadedFile(file) {
    hideError();
    if (!validateSelectedFile(file)) {
      clearUploadedFile();
      return;
    }

    selectedFile = file;
    fileNameEl.textContent = file.name;
    fileSizeEl.textContent = formatBytes(file.size);
    filePreview.classList.remove("hidden");
  }

  function clearUploadedFile() {
    selectedFile = null;
    resumeInput.value = "";
    filePreview.classList.add("hidden");
    fileNameEl.textContent = "resume.pdf";
    fileSizeEl.textContent = "0 KB";
  }

  // ================= FILE UPLOAD EVENTS =================
  browseBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    resumeInput.click();
  });

  dropzone.addEventListener("click", () => {
    resumeInput.click();
  });

  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      resumeInput.click();
    }
  });

  resumeInput.addEventListener("change", () => {
    if (resumeInput.files && resumeInput.files[0]) {
      setUploadedFile(resumeInput.files[0]);
    }
  });

  dropzone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropzone.classList.add("drag-over");
  });

  dropzone.addEventListener("dragleave", () => {
    dropzone.classList.remove("drag-over");
  });

  dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzone.classList.remove("drag-over");
    const files = event.dataTransfer?.files;
    if (files && files[0]) {
      setUploadedFile(files[0]);
    }
  });

  removeFileBtn.addEventListener("click", () => {
    clearUploadedFile();
    hideError();
  });

  // ================= JOB DESCRIPTION HELPERS =================
  function updateJdCharCount() {
    jdCharCount.textContent = `${jobDescription.value.length} characters`;
  }

  jobDescription.addEventListener("input", updateJdCharCount);

  sampleJdBtn.addEventListener("click", () => {
    jobDescription.value =
      "We are looking for a Full-Stack Python Developer to join our product engineering team.\n\n" +
      "Responsibilities:\n" +
      "- Build and maintain scalable REST APIs using Python and Flask.\n" +
      "- Develop responsive user interfaces with HTML5, CSS3, and Vanilla JavaScript.\n" +
      "- Integrate LLM APIs (such as Google Gemini) and document parsing pipelines.\n" +
      "- Collaborate with product and design teams in an agile environment.\n\n" +
      "Required Skills:\n" +
      "- Strong Python, Flask, REST API design, SQL/PostgreSQL, and Git.\n" +
      "- Experience with HTML, CSS, JavaScript, and JSON data validation.\n" +
      "- Good communication, problem-solving, and teamwork skills.\n" +
      "- Nice to have: Docker, automated testing (pytest), and cloud deployment.";
    updateJdCharCount();
    hideError();
  });

  // ================= LOADING ANIMATION =================
  function startLoadingAnimation() {
    loadingPanel.classList.remove("hidden");
    analyseBtn.disabled = true;

    const steps = [
      { el: lStep1, text: "Extracting resume text and checking PDF structure..." },
      { el: lStep2, text: "Comparing skills, keywords, and experience against the job description..." },
      { el: lStep3, text: "Generating personalized strengths, gaps, and AI recommendations..." },
    ];

    let stepIndex = 0;
    const applyStep = (idx) => {
      steps.forEach((s, i) => {
        s.el.classList.toggle("active", i === idx);
      });
      loadingStepText.textContent = steps[idx].text;
    };

    applyStep(0);
    loadingInterval = setInterval(() => {
      stepIndex = (stepIndex + 1) % steps.length;
      applyStep(stepIndex);
    }, 1800);
  }

  function stopLoadingAnimation() {
    if (loadingInterval) {
      clearInterval(loadingInterval);
      loadingInterval = null;
    }
    loadingPanel.classList.add("hidden");
    analyseBtn.disabled = false;
  }

  // ================= DASHBOARD RENDERING =================
  function animateNumber(element, targetValue, suffix = "") {
    const duration = 850;
    const startTime = performance.now();

    function tick(now) {
      const elapsed = now - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(eased * targetValue);
      element.textContent = `${current}${suffix}`;
      if (progress < 1) {
        requestAnimationFrame(tick);
      }
    }
    requestAnimationFrame(tick);
  }

  function renderChips(container, items, chipClass, emptyText) {
    container.innerHTML = "";
    if (!Array.isArray(items) || items.length === 0) {
      const span = document.createElement("span");
      span.className = "empty-note";
      span.textContent = emptyText;
      container.appendChild(span);
      return;
    }

    items.forEach((item) => {
      const chip = document.createElement("span");
      chip.className = `chip ${chipClass}`;
      chip.textContent = item;
      container.appendChild(chip);
    });
  }

  function renderList(container, items, emptyText) {
    container.innerHTML = "";
    if (!Array.isArray(items) || items.length === 0) {
      const li = document.createElement("li");
      li.className = "empty-note";
      li.textContent = emptyText;
      container.appendChild(li);
      return;
    }

    items.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      container.appendChild(li);
    });
  }

  function renderDashboard(analysis, filename) {
    lastAnalysisData = analysis;
    lastAnalysedFilename = filename || "resume.pdf";
    dashFileName.textContent = lastAnalysedFilename;

    // A. ATS Score + Animated Circular Indicator
    const atsScore = Math.max(0, Math.min(100, Number(analysis.ats_score) || 0));
    const offset = ATS_CIRCLE_CIRCUMFERENCE * (1 - atsScore / 100);
    atsCircleBar.style.strokeDasharray = `${ATS_CIRCLE_CIRCUMFERENCE}`;
    atsCircleBar.style.strokeDashoffset = `${ATS_CIRCLE_CIRCUMFERENCE}`;
    requestAnimationFrame(() => {
      atsCircleBar.style.strokeDashoffset = `${offset}`;
    });
    animateNumber(atsScoreValue, atsScore);

    atsScoreBadge.className = "score-badge";
    if (atsScore >= 75) {
      atsScoreBadge.classList.add("high");
      atsScoreBadge.textContent = "Strong Estimated Match";
    } else if (atsScore >= 50) {
      atsScoreBadge.classList.add("medium");
      atsScoreBadge.textContent = "Moderate Estimated Match";
    } else {
      atsScoreBadge.classList.add("low");
      atsScoreBadge.textContent = "Needs Improvement";
    }
    atsEvaluation.textContent = analysis.ats_evaluation || "";

    // B. Personal Information
    candidateName.textContent = analysis.candidate_name || "Not provided";
    candidateEmail.textContent = analysis.email || "Not provided";
    candidatePhone.textContent = analysis.phone || "Not provided";

    // D. Resume Summary
    resumeSummary.textContent = analysis.summary || "No summary generated.";

    // E. Job Matching
    const matchPct = Math.max(0, Math.min(100, Number(analysis.job_match_percentage) || 0));
    jobMatchBar.style.width = "0%";
    requestAnimationFrame(() => {
      jobMatchBar.style.width = `${matchPct}%`;
    });
    animateNumber(jobMatchPercent, matchPct, "%");
    relevantExperience.textContent = analysis.relevant_experience || "";

    renderChips(matchingKeywords, analysis.matching_keywords, "chip-success", "No matching keywords identified.");
    renderChips(missingKeywords, analysis.missing_keywords, "chip-warning", "No missing keywords identified.");

    // C. Skills Analysis
    renderChips(technicalSkills, analysis.technical_skills, "", "No technical skills extracted.");
    renderChips(softSkills, analysis.soft_skills, "chip-blue", "No soft skills extracted.");
    renderChips(matchingSkills, analysis.matching_skills, "chip-success", "No matching skills identified.");
    renderChips(missingSkills, analysis.missing_skills, "chip-warning", "No missing skills identified.");

    // F. Strengths, G. Weaknesses, H. Recommendations
    renderList(strengthsList, analysis.strengths, "No specific strengths noted.");
    renderList(weaknessesList, analysis.weaknesses, "No specific weaknesses noted.");
    renderList(recommendationsList, analysis.recommendations, "No additional recommendations.");

    dashboardSection.classList.remove("hidden");
    if (window.lucide) {
      window.lucide.createIcons();
    }
    dashboardSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ================= FORM SUBMIT =================
  analyseForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideError();

    if (!selectedFile) {
      showError("Please upload your PDF resume before clicking Analyse Resume.");
      return;
    }

    const jdText = jobDescription.value.trim();
    if (jdText.length < 20) {
      showError("Please enter a job description (at least 20 characters) to match your resume against.");
      jobDescription.focus();
      return;
    }

    const formData = new FormData();
    formData.append("resume", selectedFile);
    formData.append("job_description", jdText);

    startLoadingAnimation();

    try {
      const response = await fetch("/api/analyse", {
        method: "POST",
        body: formData,
      });

      const payload = await response.json().catch(() => null);
      if (!response.ok || !payload || !payload.success) {
        const msg = payload?.error || "Unable to analyse your resume. Please check your input and try again.";
        showError(msg);
        return;
      }

      renderDashboard(payload.analysis, payload.filename);
    } catch (_err) {
      showError("Could not connect to the Flask backend server. Make sure app.py is running.");
    } finally {
      stopLoadingAnimation();
    }
  });

  // ================= DASHBOARD ACTIONS =================
  downloadPdfBtn.addEventListener("click", async () => {
    if (!lastAnalysisData) return;

    const originalHtml = downloadPdfBtn.innerHTML;
    downloadPdfBtn.disabled = true;
    downloadPdfBtn.textContent = "Generating PDF...";

    try {
      const response = await fetch("/api/download-report", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          analysis: lastAnalysisData,
          filename: lastAnalysedFilename,
        }),
      });

      if (!response.ok) {
        throw new Error("PDF generation failed");
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "AI_Resume_Analysis_Report.pdf";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (_err) {
      showError("Failed to download the PDF report. Please try again.");
      document.getElementById("upload-section").scrollIntoView({ behavior: "smooth" });
    } finally {
      downloadPdfBtn.disabled = false;
      downloadPdfBtn.innerHTML = originalHtml;
      if (window.lucide) {
        window.lucide.createIcons();
      }
    }
  });

  analyseAnotherBtn.addEventListener("click", () => {
    clearUploadedFile();
    hideError();
    document.getElementById("upload-section").scrollIntoView({ behavior: "smooth" });
  });

  clearResultsBtn.addEventListener("click", () => {
    lastAnalysisData = null;
    dashboardSection.classList.add("hidden");
    clearUploadedFile();
    jobDescription.value = "";
    updateJdCharCount();
    hideError();
    document.getElementById("upload-section").scrollIntoView({ behavior: "smooth" });
  });
});
