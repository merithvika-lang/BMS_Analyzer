"""
Simulink BMS Analyzer - Single File
Parses .slx files and extracts BMS-specific information
No external dependencies - uses only Python built-in libraries
"""

import zipfile
import xml.etree.ElementTree as ET
import re
import os
import json
from collections import Counter
from typing import Dict, List, Any, Optional


class SimulinkAnalyzer:
    """
    Parse Simulink .slx files and extract BMS-related information.
    .slx files are ZIP archives containing XML model data.
    """
    
    def __init__(self, slx_path: str):
        self.slx_path = slx_path
        self.blocks = []
        self.block_types = {}
        self.controllers = []
        self.parameters = {}
        self.algorithms = {}
        self.subsystems = []
        self.signals = []
        self.is_valid = False
        self.error = None
        
    def parse(self) -> bool:
        """Parse the .slx file and extract all information"""
        try:
            with zipfile.ZipFile(self.slx_path, 'r') as zip_ref:
                xml_content = self._extract_xml(zip_ref)
                if not xml_content:
                    self.error = "No XML content found in .slx file"
                    return False
                
                self._parse_xml(xml_content)
                self._extract_subsystems()
                self._extract_signals()
                self._detect_algorithms()  # Now runs after subsystems are extracted
                self.is_valid = True
                return True
                
        except zipfile.BadZipFile:
            self.error = "Invalid .slx file - not a valid ZIP archive"
            return False
        except Exception as e:
            self.error = f"Error parsing .slx: {str(e)}"
            return False
    
    def _extract_xml(self, zip_ref) -> str:
        """Extract XML content from the .slx archive"""
        possible_paths = [
            'simulink/blockdiagram.xml',
            'model.xml',
            'blockdiagram.xml',
            'simulink/model.xml',
            'metadata.xml'
        ]
        
        for path in possible_paths:
            try:
                content = zip_ref.read(path)
                return content.decode('utf-8', errors='ignore')
            except KeyError:
                continue
        
        xml_files = [f for f in zip_ref.namelist() if f.endswith('.xml')]
        for xml_file in xml_files:
            try:
                content = zip_ref.read(xml_file)
                return content.decode('utf-8', errors='ignore')
            except:
                continue
        
        return ''
    
    def _parse_xml(self, xml_str: str):
        """Parse XML to extract block information"""
        try:
            root = ET.fromstring(xml_str)
            
            for block in root.findall('.//Block'):
                block_info = self._extract_block_info(block)
                if block_info:
                    self.blocks.append(block_info)
                    
                    btype = block_info['type']
                    self.block_types[btype] = self.block_types.get(btype, 0) + 1
                    
                    if 'Controller' in btype or 'PID' in btype or 'Controller' in block_info['name']:
                        self.controllers.append(block_info['name'])
                    
                    if block_info['parameters']:
                        self.parameters[block_info['name']] = block_info['parameters']
            
            if not self.blocks:
                for block in root.findall('.//BlockInfo'):
                    block_info = self._extract_block_info(block)
                    if block_info:
                        self.blocks.append(block_info)
            
            if not self.blocks:
                self._parse_with_regex(xml_str)
                
        except ET.ParseError:
            self._parse_with_regex(xml_str)
    
    def _extract_block_info(self, block_element) -> Dict:
        """Extract information from a block XML element"""
        block_info = {
            'name': block_element.get('Name', 'Unknown'),
            'type': block_element.get('BlockType', 'Unknown'),
            'path': block_element.get('Path', ''),
            'parameters': {}
        }
        
        for param in block_element.findall('.//P'):
            param_name = param.get('Name', 'Unknown')
            param_value = param.text if param.text else ''
            block_info['parameters'][param_name] = param_value
        
        for param in block_element.findall('.//Parameter'):
            param_name = param.get('name', 'Unknown')
            param_value = param.get('value', '')
            block_info['parameters'][param_name] = param_value
        
        return block_info
    
    def _parse_with_regex(self, xml_str: str):
        """Fallback: Extract blocks using regex"""
        block_pattern = r'<Block[^>]*Name="([^"]*)"[^>]*BlockType="([^"]*)"[^>]*>'
        matches = re.findall(block_pattern, xml_str)
        
        for name, block_type in matches:
            self.blocks.append({
                'name': name,
                'type': block_type,
                'path': '',
                'parameters': {}
            })
            self.block_types[block_type] = self.block_types.get(block_type, 0) + 1
    
    def _extract_subsystems(self):
        """Extract subsystem information from blocks"""
        self.subsystems = []
        for block in self.blocks:
            if 'SubSystem' in block['type'] or 'Subsystem' in block['type']:
                self.subsystems.append({
                    'name': block['name'],
                    'type': block['type'],
                    'parameters': block.get('parameters', {})
                })
    
    def _extract_signals(self):
        """Extract signal/port information"""
        self.signals = []
        for block in self.blocks:
            if 'Port' in block['type'] or 'Signal' in block['type'] or 'SignalSpecification' in block['type']:
                self.signals.append({
                    'name': block['name'],
                    'type': block['type'],
                    'parameters': block.get('parameters', {})
                })
    
    def _detect_algorithms(self):
        """Detect BMS algorithms from blocks AND subsystem parameters"""
        
        bms_keywords = {
            'soc_estimation': [
                'SOC', 'SOC_CC', 'SOC_EKF', 'SOC_NN', 'SoC', 'State of Charge',
                'Coulomb', 'Kalman', 'EKF', 'Estim', 'state-of-charge'
            ],
            'thermal_management': [
                'Temperature', 'Thermal', 'Cooling', 'Heat', 'Therm', 'Temp',
                'Cell_Temperatures', 'ThermalModel', 'CellHighTemp', 'CellLowTemp'
            ],
            'cell_balancing': [
                'Balancing', 'Balance', 'BalCmd', 'Cell_Balance', 'Equalization',
                'Passive', 'Active'
            ],
            'fault_detection': [
                'Fault', 'Faults', 'Flt', 'Diagnostic', 'Protection', 'Safety',
                'OverCurr', 'OverVolt', 'UnderVolt', 'HighTemp', 'LowTemp',
                'VoltSensor', 'ChrgCntct', 'InvtrCntct', 'PackOverCurr',
                'CellHighTempFlt', 'CellLowTempFlt', 'CellOverVoltFlt', 'CellUnderVoltFlt'
            ],
            'bms_controller': [
                'BMS', 'Controller', 'State_Machine', 'Cmd', 'Info',
                'BMS_Cmd', 'BMS_Info', 'BMS_State'
            ],
            'parameter_estimation': [
                'Parameter', 'Estimation', 'Identification', 'Estimator', 'Param',
                'Estim', 'CellParamEst'
            ]
        }
        
        self.algorithms = {algo: False for algo in bms_keywords}
        
        # 1. Check all blocks (names and types)
        for block in self.blocks:
            block_text = f"{block['name']} {block['type']}".lower()
            for algo, keywords in bms_keywords.items():
                if any(k.lower() in block_text for k in keywords):
                    self.algorithms[algo] = True
        
        # 2. Check subsystem parameters (THIS IS THE KEY FIX)
        for sub in self.subsystems:
            params = sub.get('parameters', {})
            
            # Check OutputSignals
            output_signals = params.get('OutputSignals', '')
            if output_signals:
                for algo, keywords in bms_keywords.items():
                    if any(k.lower() in output_signals.lower() for k in keywords):
                        self.algorithms[algo] = True
            
            # Check PropagatedSignals
            prop_signals = params.get('PropagatedSignals', '')
            if prop_signals:
                for algo, keywords in bms_keywords.items():
                    if any(k.lower() in prop_signals.lower() for k in keywords):
                        self.algorithms[algo] = True
            
            # Check subsystem Name
            sub_name = sub.get('name', '')
            if sub_name:
                for algo, keywords in bms_keywords.items():
                    if any(k.lower() in sub_name.lower() for k in keywords):
                        self.algorithms[algo] = True
        
        # 3. Check signal specifications
        for signal in self.signals:
            signal_text = f"{signal['name']} {signal['type']}".lower()
            for algo, keywords in bms_keywords.items():
                if any(k.lower() in signal_text for k in keywords):
                    self.algorithms[algo] = True
    
    def get_bms_score(self) -> float:
        """Calculate a BMS completeness score (0-100)"""
        if not self.is_valid:
            return 0.0
        
        score = 0
        weights = {
            'soc_estimation': 20,
            'thermal_management': 20,
            'cell_balancing': 20,
            'fault_detection': 20,
            'bms_controller': 10,
            'parameter_estimation': 10
        }
        
        for algo, found in self.algorithms.items():
            if found:
                score += weights.get(algo, 0)
        
        if len(self.subsystems) > 3:
            score += 5
        
        if len(self.signals) > 5:
            score += 5
        
        return min(score, 100)
    
    def generate_report(self) -> Dict:
        """Generate a comprehensive report"""
        if not self.is_valid:
            return {
                'valid': False,
                'error': self.error,
                'total_blocks': 0,
                'block_types': {},
                'controllers': [],
                'subsystems': [],
                'signals': [],
                'algorithms': {},
                'bms_score': 0,
                'is_bms': False,
                'recommendations': ['Model could not be parsed. Please check the file.']
            }
        
        recommendations = []
        if not self.algorithms.get('soc_estimation'):
            recommendations.append("Add SOC estimation algorithm (e.g., Kalman filter)")
        if not self.algorithms.get('cell_balancing'):
            recommendations.append("Add cell balancing logic (passive or active)")
        if not self.algorithms.get('fault_detection'):
            recommendations.append("Add fault detection and protection logic")
        if not self.algorithms.get('thermal_management'):
            recommendations.append("Add thermal management for battery safety")
        if len(self.subsystems) < 3:
            recommendations.append("Organize model into subsystems for better structure")
        
        is_bms = any(self.algorithms.values())
        
        return {
            'valid': True,
            'error': None,
            'total_blocks': len(self.blocks),
            'block_types': self.block_types,
            'controllers': self.controllers,
            'subsystems': self.subsystems[:10],
            'signals': self.signals[:10],
            'algorithms': self.algorithms,
            'bms_score': self.get_bms_score(),
            'is_bms': is_bms,
            'recommendations': recommendations,
            'file_name': os.path.basename(self.slx_path)
        }
    
    def print_report(self):
        """Print a formatted report to console"""
        report = self.generate_report()
        
        print("\n" + "="*60)
        print("SIMULINK BMS ANALYSIS REPORT")
        print("="*60)
        print(f"File: {report['file_name']}")
        print(f"Valid: {'✅ Yes' if report['valid'] else '❌ No'}")
        
        if report.get('error'):
            print(f"Error: {report['error']}")
            return
        
        print(f"\nTotal Blocks: {report['total_blocks']}")
        print(f"BMS Score: {report['bms_score']}/100")
        print(f"Is BMS Model: {'✅ Yes' if report['is_bms'] else '❌ No'}")
        
        print("\n--- BMS Algorithms Detected ---")
        for algo, found in report['algorithms'].items():
            print(f"  {'✅' if found else '❌'} {algo}")
        
        print("\n--- Recommendations ---")
        for rec in report['recommendations']:
            print(f"  💡 {rec}")
        
        print("\n" + "="*60)


# ============================================================
# USAGE
# ============================================================

def analyze_simulink_file(file_path: str):
    """Quick function to analyze a Simulink file"""
    analyzer = SimulinkAnalyzer(file_path)
    if analyzer.parse():
        analyzer.print_report()
        return analyzer.generate_report()
    else:
        print(f"❌ Error: {analyzer.error}")
        return None


def batch_analyze(folder_path: str):
    """Analyze all .slx files in a folder"""
    slx_files = []
    for root, dirs, files in os.walk(folder_path):
        for file in files:
            if file.endswith('.slx'):
                slx_files.append(os.path.join(root, file))
    
    if not slx_files:
        print(f"No .slx files found in {folder_path}")
        return []
    
    print(f"Found {len(slx_files)} .slx file(s)\n")
    results = []
    
    for slx_file in slx_files:
        print(f"Analyzing: {os.path.basename(slx_file)}")
        analyzer = SimulinkAnalyzer(slx_file)
        if analyzer.parse():
            report = analyzer.generate_report()
            results.append(report)
            print(f"  ✅ Score: {report['bms_score']}/100, Algorithms: {sum(report['algorithms'].values())}/{len(report['algorithms'])}")
        else:
            print(f"  ❌ Error: {analyzer.error}")
        print()
    
    return results