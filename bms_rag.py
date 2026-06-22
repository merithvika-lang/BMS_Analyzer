"""
BMS RAG System - True RAG with Gemini API
Supports both: General BMS Knowledge + Schematic Analysis
"""

import os
import re
from typing import Dict, List, Optional
from pathlib import Path

# ============================================================
# LOAD API KEY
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

# ============================================================
# IMPORTS
# ============================================================

from google import genai
from google.genai import types


class BMSKnowledgeBase:
    """Verified BMS knowledge base for general questions"""
    
    def __init__(self):
        self.knowledge = {
            "bms_overview": """
A Battery Management System (BMS) is an electronic system that manages a rechargeable battery pack.

KEY FUNCTIONS:
1. Cell voltage monitoring — measures voltage of each individual cell
2. State of Charge (SOC) estimation — estimates remaining battery capacity
3. State of Health (SOH) estimation — estimates battery degradation
4. Cell balancing — equalizes voltage across cells
5. Thermal management — monitors and controls battery temperature
6. Fault protection — detects and responds to dangerous conditions

WHY BMS IS REQUIRED:
- Prevents overcharging and over-discharging (fire risk)
- Maximizes battery life and performance
- Ensures safe operation of lithium-ion batteries
""",
            "soc_estimation": """
State of Charge (SOC) is the percentage of remaining battery capacity.

COMMON SOC ESTIMATION METHODS:
1. Coulomb Counting: Integrates current over time
2. Kalman Filtering: Advanced state estimation
3. Neural Networks: Machine learning approach
4. Voltage-Based Estimation: Using open-circuit voltage
""",
            "cell_balancing": """
Cell balancing ensures all cells in a battery pack have the same voltage.

TYPES OF BALANCING:
1. PASSIVE BALANCING: Excess energy dissipated as heat through resistors
2. ACTIVE BALANCING: Energy transferred between cells
""",
            "thermal_management": """
Thermal management maintains battery cells within safe temperature ranges.

SAFE TEMPERATURE RANGE:
- Optimal: 15°C to 35°C
- Operating: -20°C to 60°C
- Charging: 0°C to 45°C
""",
            "protection": """
BMS provides multiple protection features for safety.

PROTECTION TYPES:
1. OVERCURRENT PROTECTION
2. OVERVOLTAGE PROTECTION
3. UNDERVOLTAGE PROTECTION
4. OVERTEMPERATURE PROTECTION
5. SHORT CIRCUIT PROTECTION
""",
            "battery_monitor_ic": """
Common Battery Monitor ICs:
1. BQ76940 (TI) - 16 cells
2. BQ76952 (TI) - 16 cells, advanced
3. LTC6804 (Analog Devices) - 12 cells, high accuracy
4. MAX17853 (Maxim) - 14 cells, automotive-grade
""",
            "fets": """
FETs in BMS:
- Used for charge/discharge control
- Disconnect battery during faults
- Common: CSD18532, IRFZ44, IRLZ44
""",
            "can_protocol": """
CAN Protocol in BMS:
- Communicates with vehicle systems
- Shares battery status (SOC, temperature, faults)
- Common transceivers: PCA82C251, MCP2551, TJA1050
""",
            "bms_topology": """
BMS Topologies:
1. CENTRALIZED: Single controller for all cells
2. DISTRIBUTED: Multiple controllers, each managing a group
3. MODULAR: Main controller with slave boards
"""
        }
    
    def search(self, query: str) -> List[Dict]:
        """Search the knowledge base"""
        query_lower = query.lower()
        results = []
        
        keyword_map = {
            'bms': 'bms_overview',
            'what is bms': 'bms_overview',
            'soc': 'soc_estimation',
            'state of charge': 'soc_estimation',
            'coulomb': 'soc_estimation',
            'kalman': 'soc_estimation',
            'balancing': 'cell_balancing',
            'thermal': 'thermal_management',
            'temperature': 'thermal_management',
            'protection': 'protection',
            'overcurrent': 'protection',
            'overvoltage': 'protection',
            'monitor ic': 'battery_monitor_ic',
            'bq76940': 'battery_monitor_ic',
            'bq76952': 'battery_monitor_ic',
            'ltc6804': 'battery_monitor_ic',
            'fet': 'fets',
            'mosfet': 'fets',
            'can': 'can_protocol',
            'topology': 'bms_topology',
        }
        
        for keyword, key in keyword_map.items():
            if keyword in query_lower:
                if key not in [r['key'] for r in results]:
                    results.append({
                        'key': key,
                        'content': self.knowledge.get(key, ''),
                        'relevance': 1.0
                    })
        
        if not results:
            words = [w for w in query_lower.split() if len(w) > 3]
            for key, content in self.knowledge.items():
                content_lower = content.lower()
                score = sum(1 for word in words if word in content_lower)
                if score > 0:
                    results.append({
                        'key': key,
                        'content': content,
                        'relevance': min(score / 5, 1.0)
                    })
        
        results.sort(key=lambda x: x['relevance'], reverse=True)
        return results[:3]


class BMSRAGSystem:
    """Complete RAG System with Gemini - Supports both modes"""
    
    def __init__(self, components=None, labels=None):
        # Store schematic data if provided
        self.components = components or []
        self.labels = labels or []
        self.conversation_history = []
        self.mode = 'analysis' if self.components else 'learning'
        
        print(f"🔍 BMSRAGSystem initialized with {len(self.components)} components")
        print(f"   Mode: {self.mode}")
        
        # General knowledge base
        self.kb = BMSKnowledgeBase()
        
        # Initialize Gemini
        self.api_key = GEMINI_API_KEY
        if not self.api_key:
            print("❌ GEMINI_API_KEY not found")
            self.use_ai = False
            return
        
        try:
            self.client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(api_version="v1")
            )
            self.model_name = "models/gemini-2.5-flash"
            self.use_ai = True
            print(f"✅ Gemini enabled: {self.model_name}")
        except Exception as e:
            print(f"❌ Gemini init failed: {e}")
            self.use_ai = False
    
    def switch_mode(self, mode: str):
        """Switch between analysis and learning mode"""
        if mode in ['analysis', 'learning']:
            self.mode = mode
            print(f"📌 Switched to {mode} mode")
    
    def _get_schematic_text(self) -> str:
        """Convert components to text for analysis"""
        lines = []
        for sym in self.components[:50]:
            ref = ''
            value = ''
            comp_type = sym.entryName if hasattr(sym, 'entryName') else ''
            
            if hasattr(sym, 'properties'):
                for prop in sym.properties:
                    if prop.key == 'Reference':
                        ref = prop.value
                    if prop.key == 'Value':
                        value = prop.value
            
            if ref:
                lines.append(f"- {ref}: {value} (Type: {comp_type})")
        
        return "\n".join(lines)
    
    def _is_schematic_question(self, query: str) -> bool:
        """Check if question is about the schematic"""
        query_lower = query.lower()
        
        if re.search(r'[A-Z]+[\d_]+', query):
            return True
        
        keywords = ['component', 'schematic', 'design', 'circuit', 'resistor', 
                   'capacitor', 'ic', 'fet', 'mosfet', 'diode', 'connector',
                   'value', 'part', 'in this', 'uploaded']
        
        for kw in keywords:
            if kw in query_lower:
                return True
        return False
    
    def answer(self, query: str) -> Dict:
        """Answer using RAG"""
        if not query or len(query.strip()) < 3:
            return {
                'answer': "Please ask a specific question.",
                'sources': [],
                'mode': self.mode
            }
        
        # Determine if we should use schematic analysis
        use_analysis = self.mode == 'analysis' and self.components
        
        if use_analysis and self._is_schematic_question(query):
            # Analysis Mode: Answer based on schematic
            schematic_text = self._get_schematic_text()
            
            if not schematic_text:
                return {
                    'answer': "No schematic data available to analyze.",
                    'sources': [],
                    'mode': 'analysis'
                }
            
            # Build prompt for schematic analysis
            prompt = f"""Answer the question based ONLY on the schematic data below.
If the information is not in the data, say "I don't have that information."

SCHEMATIC DATA:
{schematic_text}

QUESTION: {query}

ANSWER (based ONLY on the schematic data):"""
            
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt
                )
                answer = response.text.strip()
                if not answer:
                    answer = "I couldn't generate an answer. Please rephrase."
                
                return {
                    'answer': answer,
                    'sources': ['Schematic'],
                    'mode': 'analysis'
                }
            except Exception as e:
                print(f"⚠️ Gemini error: {e}")
                return {
                    'answer': f"Components in this schematic:\n\n{schematic_text[:500]}",
                    'sources': ['Schematic (fallback)'],
                    'mode': 'analysis'
                }
        
        else:
            # Learning Mode: General BMS knowledge
            results = self.kb.search(query)
            
            if not results:
                return {
                    'answer': """I don't have information about that.

I can help with:
- BMS overview (what, why, functions)
- SOC estimation methods
- Cell balancing
- Thermal management
- Protection features
- Battery monitor ICs
- FETs in BMS
- CAN protocol
- BMS topology""",
                    'sources': [],
                    'mode': 'learning'
                }
            
            context = "\n\n---\n\n".join([r['content'] for r in results])
            sources = [r['key'].replace('_', ' ').title() for r in results]
            
            if self.use_ai:
                prompt = f"""Answer the question using ONLY the information below.
If the information doesn't contain the answer, say "I don't have that information."

INFORMATION:
{context}

QUESTION: {query}

ANSWER (based ONLY on the information above):"""
                
                try:
                    response = self.client.models.generate_content(
                        model=self.model_name,
                        contents=prompt
                    )
                    answer = response.text.strip()
                    if not answer:
                        answer = context[:300]
                except Exception as e:
                    print(f"⚠️ Gemini error: {e}")
                    answer = context[:300] + "\n\n(Use this as fallback.)"
            else:
                answer = context[:300]
            
            return {
                'answer': answer,
                'sources': sources,
                'mode': 'learning'
            }
    
    def get_suggested_questions(self) -> List[str]:
        """Get suggested questions based on mode"""
        if self.mode == 'analysis' and self.components:
            return [
                "What components are in this design?",
                "How many resistors are used?",
                "What is the value of R7?",
                "Is there a battery monitor IC?"
            ]
        else:
            return [
                "What is a BMS?",
                "How does SOC estimation work?",
                "What is cell balancing?",
                "What are BMS protection features?",
                "What FETs are used in BMS?"
            ]


# ============================================================
# TEST
# ============================================================

def test():
    print("="*60)
    print("BMS RAG SYSTEM TEST")
    print("="*60)
    
    rag = BMSRAGSystem()
    
    questions = [
        "What is a BMS?",
        "How does SOC estimation work?",
        "What FETs are used in BMS?"
    ]
    
    for q in questions:
        print(f"\nQ: {q}")
        result = rag.answer(q)
        print(f"A: {result['answer'][:300]}...")
        print(f"Mode: {result['mode']}")
    
    print("\n" + "="*60)
    print("✅ Test Complete")


if __name__ == "__main__":
    test()