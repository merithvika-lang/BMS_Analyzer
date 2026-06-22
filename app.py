"""
Flask Backend for BMS Design Analyzer
"""

import os
import tempfile
import shutil
import traceback
from flask import Flask, request, jsonify, send_file, render_template
from werkzeug.utils import secure_filename

from bms_unified_analyzer import BMSUnifiedAnalyzer
from bms_rag import BMSRAGSystem

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024
app.config['SECRET_KEY'] = 'bms-analyzer-secret-key'

UPLOAD_FOLDER = tempfile.mkdtemp()
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

ALLOWED_EXTENSIONS = {'sch', 'kicad_sch', 'kicad_pcb', 'slx', 'mdl'}

qa_instances = {}
last_analysis_data = {}


def allowed_file(filename):
    if not filename or '.' not in filename:
        return False
    return filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route('/')
def index():
    """Serve the main page"""
    return render_template('index.html')


@app.route('/analyze', methods=['POST'])
def analyze():
    global last_analysis_data, qa_instances
    try:
        print("="*60)
        print("ANALYZE REQUEST RECEIVED")
        print("="*60)
        
        # Folder upload
        if 'files[]' in request.files:
            files = request.files.getlist('files[]')
            if files and len(files) > 0:
                valid_files = [f for f in files if f and f.filename]
                if valid_files:
                    folder_path = tempfile.mkdtemp()
                    for file in valid_files:
                        if file.filename:
                            filename = file.filename
                            if filename.startswith('/'):
                                filename = filename[1:]
                            target_path = os.path.join(folder_path, filename)
                            os.makedirs(os.path.dirname(target_path), exist_ok=True)
                            file.save(target_path)
                    
                    analyzer = BMSUnifiedAnalyzer()
                    result = analyzer.analyze(folder_path)
                    shutil.rmtree(folder_path, ignore_errors=True)
                    
                    last_analysis_data = result
                    components = result.get('components', [])
                    labels = result.get('labels', [])
                    
                    print(f"📊 Storing {len(components)} components for Q&A")
                    qa_instances['default'] = BMSRAGSystem(components, labels)
                    
                    return jsonify(result)
        
        # Single file upload
        file = request.files.get('file')
        if not file or file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        if not allowed_file(file.filename):
            return jsonify({
                'error': f'Unsupported file type: {file.filename}',
                'supported': list(ALLOWED_EXTENSIONS)
            }), 400
        
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)
        
        try:
            analyzer = BMSUnifiedAnalyzer()
            result = analyzer.analyze(file_path)
            
            last_analysis_data = result
            components = result.get('components', [])
            labels = result.get('labels', [])
            
            print(f"📊 Storing {len(components)} components for Q&A")
            qa_instances['default'] = BMSRAGSystem(components, labels)
            
            if 'error' in result:
                return jsonify(result), 400
            
            return jsonify(result)
        
        finally:
            if os.path.exists(file_path):
                os.remove(file_path)
    
    except Exception as e:
        print(f"ERROR: {str(e)}")
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/qa', methods=['POST'])
def qa_answer():
    try:
        data = request.json
        if not data:
            return jsonify({'error': 'No data provided'}), 400
        
        question = data.get('question', '').strip()
        session_id = data.get('session_id', 'default')
        mode = data.get('mode', 'auto')
        
        if not question:
            return jsonify({'error': 'Please ask a question'}), 400
        
        if session_id not in qa_instances:
            components = last_analysis_data.get('components', [])
            labels = last_analysis_data.get('labels', [])
            qa_instances[session_id] = BMSRAGSystem(components, labels)
        
        qa = qa_instances[session_id]
        
        if mode in ['analysis', 'learning']:
            qa.switch_mode(mode)
        
        result = qa.answer(question)
        result['suggested_questions'] = qa.get_suggested_questions()
        
        return jsonify(result)
    
    except Exception as e:
        print(f"QA ERROR: {str(e)}")
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/qa/debug', methods=['GET'])
def qa_debug():
    try:
        session_id = request.args.get('session_id', 'default')
        
        if session_id in qa_instances:
            qa = qa_instances[session_id]
            return jsonify({
                'session_exists': True,
                'mode': qa.mode if hasattr(qa, 'mode') else 'unknown',
                'has_schematic': bool(qa.components) if hasattr(qa, 'components') else False,
                'components_count': len(qa.components) if hasattr(qa, 'components') else 0,
                'use_ai': qa.use_ai if hasattr(qa, 'use_ai') else False,
                'history_count': len(qa.conversation_history) if hasattr(qa, 'conversation_history') else 0
            })
        else:
            return jsonify({
                'session_exists': False,
                'message': 'No Q&A session found'
            })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/qa/suggested', methods=['GET'])
def qa_suggested():
    try:
        session_id = request.args.get('session_id', 'default')
        
        if session_id in qa_instances:
            qa = qa_instances[session_id]
            suggested = qa.get_suggested_questions()
        else:
            suggested = [
                "What components are in this design?",
                "How many resistors are used?",
                "Is there a battery monitor IC?",
                "What is the value of R24?"
            ]
        
        return jsonify({'suggested_questions': suggested})
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/qa/reset', methods=['POST'])
def qa_reset():
    try:
        data = request.json
        session_id = data.get('session_id', 'default')
        
        if session_id in qa_instances:
            del qa_instances[session_id]
        
        return jsonify({'status': 'reset', 'message': 'Q&A session reset'})
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/download_pdf', methods=['POST'])
def download_pdf():
    try:
        data = request.json
        if not data:
            return jsonify({'error': 'No data provided'}), 400
        
        temp_pdf = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
        temp_pdf.close()
        
        try:
            from bms_report_generator import BMSReportGenerator
            
            cleaned_data = {
                'summary': data.get('summary', {}),
                'present': data.get('present', []),
                'violations': data.get('violations', []),
                'formatted_report': data.get('formatted_report', '')
            }
            
            generator = BMSReportGenerator()
            output_path = generator.generate(cleaned_data, temp_pdf.name)
            
            if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                raise Exception("PDF file is empty or was not created")
            
            return send_file(
                output_path,
                as_attachment=True,
                download_name='bms_report.pdf',
                mimetype='application/pdf'
            )
            
        finally:
            if os.path.exists(temp_pdf.name):
                try:
                    os.remove(temp_pdf.name)
                except:
                    pass
    
    except Exception as e:
        print(f"PDF ERROR: {str(e)}")
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    print("="*60)
    print("BMS Design Analyzer")
    print("="*60)
    print("\nStarting server at http://localhost:5000")
    print("="*60)
    
    app.run(debug=True, host='0.0.0.0', port=5000)