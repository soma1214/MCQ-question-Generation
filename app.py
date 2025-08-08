import os
import tempfile
from flask import Flask, render_template, request, send_file
import pdfplumber
import docx
import google.generativeai as genai
from fpdf import FPDF

# Load API key securely (do not hard-code in source)
os.environ["GOOGLE_API_KEY"] = "AIzaSyBKoYDJz_69KKHcCqg9RGSWMTfG8ILHE5I"
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")  # e.g., "your-api-key"
if not GOOGLE_API_KEY:
    raise RuntimeError("GOOGLE_API_KEY environment variable is not set.")
genai.configure(api_key=GOOGLE_API_KEY)
model = genai.GenerativeModel("models/gemini-1.5-pro")

app = Flask(__name__)
app.config['ALLOWED_EXTENSIONS'] = {'pdf', 'txt', 'docx'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


def extract_text_from_file(file_path):
    ext = file_path.rsplit('.', 1)[1].lower()
    if ext == 'pdf':
        text_parts = []
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                t = page.extract_text()
                if t:
                    text_parts.append(t)
        return '\n'.join(text_parts)

    elif ext == 'docx':
        doc = docx.Document(file_path)
        return ' '.join(para.text for para in doc.paragraphs)

    elif ext == 'txt':
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()

    return None


def question_mcqs_generator(input_text, num_questions, max_retries=4):
    prompt = f"""
    You are an AI assistant helping the user generate multiple-choice questions (MCQs) based on the following text:
    '{input_text}'
    Please generate {num_questions} MCQs from the text. Each question should have:
    - A clear question
    - Four answer options (labeled A, B, C, D)
    - The correct answer clearly indicated
    Format:
    ## MCQ
    Question: [question]
    A) [option A]
    B) [option B]
    C) [option C]
    D) [option D]
    Correct Answer: [correct option]
    """
    # Simple retry mechanism on quota/errors
    for attempt in range(max_retries + 1):
        try:
            response = model.generate_content(prompt)
            text = response.text.strip() if hasattr(response, "text") else str(response).strip()
            return text
        except Exception as e:
            # You can inspect e to check for quota-related messages
            if attempt < max_retries:
                import time, random
                # Exponential backoff with jitter
                base = 1.0
                delay = min(60.0, base * (2 ** attempt) + random.uniform(0, 1))
                time.sleep(delay)
            else:
                raise e  # propagate after final retry


def create_pdf(mcqs, filename):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)

    # Split MCQs by "## MCQ" to format each as a block
    for mcq in mcqs.split("## MCQ"):
        block = mcq.strip()
        if block:
            pdf.multi_cell(0, 10, block)
            pdf.ln(5)  # small space between questions

    pdf.output(filename)
    return filename


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/generate', methods=['POST'])
def generate_mcqs():
    text = request.form.get('text_input', '').strip()

    # Handle uploaded file
    uploaded = request.files.get('file')
    text_from_file = None

    if uploaded and uploaded.filename != '' and allowed_file(uploaded.filename):
        # Use a secure temporary file
        with tempfile.TemporaryDirectory() as tmpdir:
            safe_filename = os.path.basename(uploaded.filename)
            file_path = os.path.join(tmpdir, safe_filename)
            uploaded.save(file_path)
            text_from_file = extract_text_from_file(file_path)

    if not text and text_from_file:
        text = text_from_file

    if not text:
        return "No valid text input provided.", 400

    # Number of MCQs requested
    try:
        num_questions = int(request.form.get('num_questions', '5'))
    except ValueError:
        num_questions = 5

    try:
        mcqs = question_mcqs_generator(text, num_questions)
    except Exception as e:
        return f"Error generating MCQs: {e}", 500

    # Create PDF
    pdf_filename = "generated_mcqs.pdf"
    create_pdf(mcqs, pdf_filename)

    return render_template('results.html', mcqs=mcqs, pdf_filename=pdf_filename)


@app.route('/download/<filename>')
def download_file(filename):
    # Send from current working directory; consider serving from a dedicated static/uploads dir
    try:
        return send_file(filename, as_attachment=True)
    except FileNotFoundError:
        return "File not found.", 404


if __name__ == "__main__":
    app.run(debug=True)