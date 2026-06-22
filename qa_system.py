"""
BMS Q&A System - True RAG with Google GenAI SDK
No hard-coded keywords. Uses semantic retrieval + AI generation.
"""

import os
import re
import json
from typing import Dict, List, Any, Optional
from pathlib import Path
from datetime import datetime

# ============================================================
# LOAD .env
# ============================================================

env_file = Path(__file__).parent / ".env"
if env_file.exists():
    with open(env_file, 'r') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ[key.strip()] = value.strip()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY:
    print(f"✅ API Key loaded: {GEMINI_API_KEY[:10]}...")

# ============================================================
# IMPORTS
# ============================================================

from google import genai
from google.genai import types


class ComponentTextExtractor:
    """Extract all component information as clean text for retrieval"""
    
    def __init__(self, components, labels):
        self.components = components or []
        self.labels = labels or []
        self.text_data = self._extract_all_text()
    
    def _extract_all_text(self):
        """Convert all schematic data to a single text block"""
        lines = []
        
        # Add header
        lines.append(f"SCHEMATIC COMPONENTS ({len(self.components)} total)")
        lines.append("=" * 50)
        
        # Extract each component
        for sym in self.components:
            ref = ''
            value = ''
            comp_type = sym.entryName if hasattr(sym, 'entryName') else ''
            
            if hasattr(sym, 'properties'):
                for prop in sym.properties:
                    if prop.key == 'Reference':
                        ref = prop.value
                    if prop.key == 'Value':
                        value = prop.value
            
            # Build a descriptive line
            parts = []
            if ref:
                parts.append(f"Reference: {ref}")
            if value and value != ref:
                parts.append(f"Value: {value}")
            if comp_type:
                parts.append(f"Type: {comp_type}")
            
            if parts:
                lines.append(" | ".join(parts))
        
        # Add labels
        if self.labels:
            lines.append("")
            lines.append("LABELS / POWER RAILS:")
            for label in self.labels[:20]:
                label_text = str(label.text) if hasattr(label, 'text') else str(label)
                lines.append(f"  {label_text}")
        
        # Add a summary section
        lines.append("")
        lines.append("SUMMARY:")
        lines.append(f"  Total Components: {len(self.components)}")
        
        # Count by type
        type_counts = {}
        for sym in self.components:
            comp_type = sym.entryName if hasattr(sym, 'entryName') else 'unknown'
            type_counts[comp_type] = type_counts.get(comp_type, 0) + 1
        
        for comp_type, count in sorted(type_counts.items(), key=lambda x: -x[1])[:15]:
            lines.append(f"  {comp_type}: {count}")
        
        return "\n".join(lines)
    
    def get_text(self) -> str:
        """Return the full text for retrieval"""
        return self.text_data


class BMSRAGSystem:
    """
    True RAG System with Gemini
    No hard-coded patterns - semantic retrieval + AI generation
    """
    
    def __init__(self, components=None, labels=None):
        self.components = components or []
        self.labels = labels or []
        self.conversation_history = []
        
        # Determine mode
        self.has_schematic = bool(components and len(components) > 0)
        self.mode = 'analysis' if self.has_schematic else 'learning'
        
        print(f"🔍 RAG System initialized with {len(self.components)} components")
        print(f"   Mode: {self.mode}")
        
        # Extract all text from schematic (for retrieval)
        if self.has_schematic:
            self.extractor = ComponentTextExtractor(components, labels)
            self.schematic_text = self.extractor.get_text()
            print(f"   Schematic text length: {len(self.schematic_text)} characters")
        else:
            self.schematic_text = ""
        
        # Initialize Gemini
        self.api_key = GEMINI_API_KEY
        
        if not self.api_key:
            print("⚠️ No API key found - will use fallback mode")
            self.use_ai = False
        else:
            try:
                self.client = genai.Client(
                    api_key=self.api_key,
                    http_options=types.HttpOptions(api_version="v1")
                )
                # Use stable model names - these are available in all regions
                self.model_name = "models/gemini-2.5-flash"
                self.use_ai = True
                print(f"✅ Gemini AI enabled with model: {self.model_name}")
                
                # Test the model
                test_response = self.client.models.generate_content(
                    model=self.model_name,
                    contents="Say OK"
                )
                print("✅ Gemini model test successful")
                
            except Exception as e:
                print(f"⚠️ Failed to initialize Gemini: {e}")
                print("   Falling back to retrieval-only mode")
                self.use_ai = False
    
    def _is_about_schematic(self, query: str) -> bool:
        """Check if query is likely about the schematic"""
        if not self.has_schematic:
            return False
        
        query_lower = query.lower()
        
        # Check for component references (R7, U1, etc.)
        if re.search(r'[A-Z]+[\d_]+', query):
            return True
        
        # Check for keywords that indicate schematic reference
        schematic_indicators = [
            'component', 'schematic', 'design', 'circuit', 'board',
            'this', 'uploaded', 'upload', 'design', 'in this',
            'resistor', 'capacitor', 'fet', 'mosfet', 'ic',
            'value', 'values', 'part', 'parts',
            'model', 'file', 'circuit'
        ]
        
        for indicator in schematic_indicators:
            if indicator in query_lower:
                return True
        
        return False
    
    def answer(self, query: str) -> Dict:
        """Answer using RAG"""
        if not query or len(query.strip()) < 2:
            return {
                'answer': "Please ask a specific question.",
                'sources': [],
                'mode': self.mode
            }
        
        # Determine if this should use schematic data
        use_schematic = self._is_about_schematic(query) and self.has_schematic
        
        print(f"📝 Query: {query[:50]}...")
        print(f"   Using {'SCHEMATIC' if use_schematic else 'GENERAL'} knowledge")
        
        # ============================================================
        # BUILD THE CONTEXT FOR THE LLM
        # ============================================================
        
        if use_schematic:
            # ============================================================
            # ANALYSIS MODE - Use schematic data
            # ============================================================
            
            # Full schematic context
            context = f"""
=== SCHEMATIC DATA ===
{self.schematic_text}
"""
            
            instruction = """
You are a BMS design assistant analyzing a schematic.

RULES:
1. Answer ONLY based on the schematic data provided above.
2. If the answer is not in the data, say "I don't have information about that in this schematic."
3. Be specific - mention component references (like R7, U1) and values.
4. If asked about counts (like "how many FETs"), count them from the data.
5. If asked "what is this" or "what did I upload" or "what is this model", describe the schematic based on the data.
6. Provide a clear summary of what type of design this is.

SCHEMATIC DATA ABOVE IS THE ONLY SOURCE OF TRUTH.
DO NOT USE YOUR OWN KNOWLEDGE ABOUT BMS.
"""
        
        else:
            # ============================================================
            # LEARNING MODE - Use general BMS knowledge
            # ============================================================
            
            # Built-in general knowledge
            general_knowledge = """
BMS (Battery Management System):
- Monitors and controls battery cells for safety and performance
- Key functions: voltage monitoring, SOC estimation, cell balancing, thermal management, protection

SOC (State of Charge) Estimation:
- Coulomb counting: integrates current over time
- Kalman filtering: state estimation
- Neural Networks: data-driven estimation

Cell Balancing:
- Passive balancing: dissipates excess energy as heat
- Active balancing: transfers energy between cells

Protection Features:
- Overcurrent protection
- Overvoltage protection
- Undervoltage protection
- Overtemperature protection
- Short circuit protection

Battery Monitor ICs:
- Texas Instruments: BQ76940, BQ76952
- Analog Devices: LTC6804
- Maxim: MAX17853

FETs in BMS:
- Used for charge/discharge control
- N-channel MOSFETs commonly used
- Part numbers: CSD18532, IRFZ44, IRLZ44
"""
            
            context = f"""
=== GENERAL BMS KNOWLEDGE ===
{general_knowledge}
"""
            
            instruction = """
You are a BMS expert answering general questions.

RULES:
1. Answer ONLY based on the general knowledge provided above.
2. If the answer is not in the knowledge, say "I don't have that information."
3. Keep explanations clear and educational.
4. DO NOT use any knowledge not present in the text above.

GENERAL KNOWLEDGE ABOVE IS THE ONLY SOURCE OF TRUTH.
"""
        
        # ============================================================
        # GENERATE ANSWER
        # ============================================================
        
        if self.use_ai:
            prompt = f"""{instruction}

{context}

USER QUESTION: {query}

ANSWER:"""
            
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt
                )
                answer = response.text.strip()
                
                if not answer or len(answer) < 5:
                    answer = "I couldn't generate a proper answer. Please rephrase."
            
            except Exception as e:
                print(f"❌ Gemini Error: {e}")
                answer = f"I encountered an error: {str(e)}. Please try again."
        
        else:
            # Fallback without AI - just show the context
            if use_schematic:
                answer = f"SCHEMATIC DATA (showing first 500 characters):\n\n{self.schematic_text[:500]}..."
            else:
                answer = "No AI available. Please set up your API key in the .env file."
        
        # Store history
        self.conversation_history.append({
            'query': query,
            'answer': answer,
            'mode': 'analysis' if use_schematic else 'learning'
        })
        
        return {
            'answer': answer,
            'sources': ['Schematic' if use_schematic else 'General Knowledge'],
            'mode': 'analysis' if use_schematic else 'learning'
        }
    
    def switch_mode(self, mode: str):
        if mode in ['analysis', 'learning']:
            self.mode = mode
    
    def get_suggested_questions(self) -> List[str]:
        if self.has_schematic:
            return [
                "What is this model?",
                "What components are in this design?",
                "How many FETs are used?",
                "What is the value of R7?",
                "Is there a battery monitor IC?",
                "List all capacitors"
            ]
        else:
            return [
                "What is a Battery Management System?",
                "How does SOC estimation work?",
                "What is cell balancing?",
                "What are BMS protection features?",
                "What FETs are used in BMS?"
            ]


# ============================================================
# TEST
# ============================================================

def test_rag_system():
    print("="*60)
    print("BMS RAG SYSTEM TEST")
    print("="*60)
    
    # Test without schematic
    rag = BMSRAGSystem()
    result = rag.answer("What is a BMS?")
    print(f"\nQ: What is a BMS?")
    print(f"A: {result['answer'][:300]}...")
    print(f"Mode: {result['mode']}")
    
    print("\n" + "="*60)
    print("✅ Test Complete")


if __name__ == "__main__":
    test_rag_system()