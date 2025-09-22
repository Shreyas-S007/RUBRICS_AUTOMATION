document.addEventListener("DOMContentLoaded", () => {
  console.log("[UI] DOMContentLoaded - initializing app.js");
  const form = document.getElementById("upload-form");
  const questionsSection = document.getElementById("questions-section");
  const questionsList = document.getElementById("questions-list");
  const questionDetails = document.getElementById("question-details");
  const questionTitle = document.getElementById("question-title");
  const questionText = document.getElementById("question-text");
  const rubricImages = document.getElementById("rubric-images");
  const solutionImages = document.getElementById("solution-images");
  const generateBtn = document.getElementById("generate-rubric-btn");
  const rubricOutput = document.getElementById("rubric-output");

  let masterData = {};
  let currentQuestion = null;

  // Handle Upload Form
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    console.log("[UI] Submit clicked - starting upload/evaluate flow");
    try {
      const questionFile = document.getElementById("question-paper").files[0];
      const rubricFile = document.getElementById("rubrics").files[0];
      const solutionFile = document.getElementById("solutions").files[0];

      if (!questionFile || !rubricFile || !solutionFile) {
        alert("Please upload all three PDFs");
        console.warn("[UI] Missing files", {
          questionFile,
          rubricFile,
          solutionFile,
        });
        return;
      }

      const formData = new FormData();
      formData.append("question_paper", questionFile);
      formData.append("rubrics", rubricFile);
      formData.append("solutions", solutionFile);

      // First upload files
      console.log("[UI] POST /upload", {
        q: questionFile?.name,
        r: rubricFile?.name,
        s: solutionFile?.name,
      });
      const uploadRes = await fetch("/upload", {
        method: "POST",
        body: formData,
      });
      console.log("[UI] /upload status", uploadRes.status);
      const uploadData = await uploadRes.json().catch((err) => {
        console.error("[UI] /upload JSON parse error", err);
        throw err;
      });
      console.log("[UI] /upload response", uploadData);
      if (uploadData.status !== "success") {
        alert(
          "Upload failed: " + (uploadData.message || uploadData.detail || "")
        );
        return;
      }

      // Then trigger evaluation
      console.log("[UI] POST /evaluate");
      const evalRes = await fetch("/evaluate", { method: "POST" });
      console.log("[UI] /evaluate status", evalRes.status);
      const evalData = await evalRes.json().catch((err) => {
        console.error("[UI] /evaluate JSON parse error", err);
        throw err;
      });
      console.log("[UI] /evaluate response", evalData);
      if (evalData.status !== "success") {
        alert(
          "Evaluation failed: " + (evalData.message || evalData.detail || "")
        );
        return;
      }

      // Fetch questions list
      console.log("[UI] GET /questions");
      const qRes = await fetch("/questions");
      console.log("[UI] /questions status", qRes.status);
      const qData = await qRes.json().catch((err) => {
        console.error("[UI] /questions JSON parse error", err);
        throw err;
      });
      console.log("[UI] /questions response", qData);
      if (qData.status !== "success") {
        alert("Failed to load questions.");
        return;
      }

      questionsList.innerHTML = "";
      qData.questions.forEach((qid) => {
        const li = document.createElement("li");
        li.textContent = qid;
        li.addEventListener("click", () => showQuestion(qid));
        questionsList.appendChild(li);
      });

      questionsSection.classList.remove("hidden");
      console.log("[UI] Questions rendered");
    } catch (err) {
      console.error("[UI] Submit flow error", err);
      alert("Unexpected error. Check console for details.");
    }
  });

  // Show selected question
  async function showQuestion(qid) {
    currentQuestion = qid;
    // fetch details for selected question
    // this ensures image paths exist and are web-served
    console.log("[UI] GET /question/" + qid);
    const res = await fetch(`/question/${qid}`);
    console.log("[UI] /question status", res.status);
    const resp = await res.json();
    if (resp.status !== "success") {
      alert("Failed to load question details");
      return;
    }
    const qData = resp.data;

    questionTitle.textContent = qid;
    questionText.textContent = qData.question;

    rubricImages.innerHTML = "";
    qData.rubric_imgs.forEach((img) => {
      const el = document.createElement("img");
      // Images are served under /data/...
      el.src = img;
      el.classList.add("preview-img");
      rubricImages.appendChild(el);
    });

    solutionImages.innerHTML = "";
    qData.solution_imgs.forEach((img) => {
      const el = document.createElement("img");
      el.src = img;
      el.classList.add("preview-img");
      solutionImages.appendChild(el);
    });

    rubricOutput.textContent = "";
    questionDetails.classList.remove("hidden");
  }

  // Generate Rubric
  generateBtn.addEventListener("click", async () => {
    if (!currentQuestion) return;

    console.log("[UI] POST /generate-rubric/" + currentQuestion);
    const res = await fetch(`/generate-rubric/${currentQuestion}`, {
      method: "POST",
    });
    const data = await res.json();
    if (data.status !== "success") {
      rubricOutput.textContent =
        "Error: " + (data.message || data.detail || "");
      return;
    }
    rubricOutput.textContent = data.rubric;
  });

  // Global error hooks to surface silent failures
  window.addEventListener("error", (e) => {
    console.error("[UI] window.onerror", e.message, e.error);
  });
  window.addEventListener("unhandledrejection", (e) => {
    console.error("[UI] unhandledrejection", e.reason || e);
  });
});
