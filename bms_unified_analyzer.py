"""
BMS Unified Analyzer
Automatically detects file type and runs appropriate analysis
"""

import os
import json
from datetime import datetime
from collections import Counter
from typing import Dict, List, Any, Optional

# Import your existing modules
from kicad_hierarchical import load_all_kicad_schematics, BMSRuleChecker
from simulink_analyzer import SimulinkAnalyzer


def clean_text(text):
    """Remove Unicode characters that break PDF generation"""
    if not text:
        return ""
    # Replace common emoji/Unicode with ASCII
    replacements = {
        '✅': '[OK]',
        '❌': '[X]',
        '🔴': '[!]',
        '🟠': '[*]',
        '🟡': '[-]',
        '⚠️': '[WARN]',
        '💡': '[TIP]',
        '📄': '',
        '📊': '',
        '📁': '',
        '📥': '',
        '🚀': '',
        '🔋': '',
        'ℹ️': '[INFO]',
        '✔️': '[OK]',
        '✖️': '[X]',
    }
    for unicode_char, ascii_char in replacements.items():
        text = text.replace(unicode_char, ascii_char)
    # Remove any remaining non-ASCII characters
    return text.encode('ascii', errors='ignore').decode('ascii')


class BMSUnifiedAnalyzer:
    """
    Unified analyzer that detects file type and runs appropriate analysis
    """
    
    def __init__(self):
        self.file_path = None
        self.file_type = None
        self.components = []
        self.labels = []
        self.files = []
        self.violations = []
        self.present = []
        self.simulink_report = None
        self.summary = {}
    
    def detect_file_type(self, path: str) -> str:
        """Detect file type based on extension or if it's a folder"""
        if os.path.isdir(path):
            return 'kicad_folder'
        
        ext = os.path.splitext(path)[1].lower()
        if ext in ['.sch', '.kicad_sch']:
            return 'kicad_schematic'
        elif ext == '.slx':
            return 'simulink'
        elif ext == '.kicad_pcb':
            return 'kicad_pcb'
        else:
            return 'unknown'
    
    def analyze(self, path: str) -> Dict:
        """Main analysis entry point"""
        self.file_path = path
        self.file_type = self.detect_file_type(path)
        
        if self.file_type == 'kicad_folder':
            return self._analyze_kicad_folder(path)
        elif self.file_type == 'kicad_schematic':
            return self._analyze_kicad_file(path)
        elif self.file_type == 'simulink':
            return self._analyze_simulink(path)
        elif self.file_type == 'kicad_pcb':
            return self._analyze_kicad_pcb(path)
        else:
            return {
                'error': f'Unsupported file type: {path}',
                'supported': ['.sch', '.kicad_sch', '.slx', '.kicad_pcb', 'folder']
            }
    
    def _analyze_kicad_file(self, file_path: str) -> Dict:
        """Analyze a single KiCad schematic file"""
        try:
            from kiutils.schematic import Schematic
            
            # Load the single file
            sch = Schematic.from_file(file_path)
            self.components = sch.schematicSymbols
            self.labels = sch.globalLabels
            self.files = [file_path]
            
            # Run rule checks
            checker = BMSRuleChecker(self.components, self.labels, self.files)
            self.violations = checker.run_all_checks()
            self.present = checker.present
            
            # Build summary - CLEAN ALL TEXT
            comp_types = Counter([sym.entryName for sym in self.components])
            self.summary = {
                'file_type': 'KiCad Schematic',
                'file_name': os.path.basename(file_path),
                'total_components': len(self.components),
                'total_violations': len(self.violations),
                'status': 'PASS' if not self.violations else 'FAIL',
                'component_types': dict(comp_types.most_common(15))
            }
            
            return self._build_report()
            
        except Exception as e:
            return {'error': str(e), 'file': file_path}
    
    def _analyze_kicad_folder(self, folder_path: str) -> Dict:
        """Analyze a folder of KiCad schematics (hierarchical)"""
        try:
            # Use your existing hierarchical loader
            self.components, self.labels, self.files = load_all_kicad_schematics(folder_path)
            
            # Run rule checks
            checker = BMSRuleChecker(self.components, self.labels, self.files)
            self.violations = checker.run_all_checks()
            self.present = checker.present
            
            # Build summary - CLEAN ALL TEXT
            comp_types = Counter([sym.entryName for sym in self.components])
            self.summary = {
                'file_type': 'KiCad Hierarchical',
                'folder_path': folder_path,
                'files_loaded': len(self.files),
                'total_components': len(self.components),
                'total_violations': len(self.violations),
                'status': 'PASS' if not self.violations else 'FAIL',
                'component_types': dict(comp_types.most_common(15))
            }
            
            return self._build_report()
            
        except Exception as e:
            return {'error': str(e), 'folder': folder_path}
    
    def _analyze_simulink(self, file_path: str) -> Dict:
        """Analyze a Simulink .slx file"""
        try:
            analyzer = SimulinkAnalyzer(file_path)
            if not analyzer.parse():
                return {'error': analyzer.error or 'Failed to parse Simulink file'}
            
            report = analyzer.generate_report()
            self.simulink_report = report
            
            # Build summary - CLEAN ALL TEXT
            self.summary = {
                'file_type': 'Simulink Model',
                'file_name': os.path.basename(file_path),
                'total_blocks': report.get('total_blocks', 0),
                'bms_score': report.get('bms_score', 0),
                'is_bms': report.get('is_bms', False),
                'algorithms': report.get('algorithms', {}),
                'status': 'PASS' if report.get('bms_score', 0) >= 60 else 'FAIL',
                'recommendations': [clean_text(r) for r in report.get('recommendations', [])]
            }
            
            return self._build_report()
            
        except Exception as e:
            return {'error': str(e), 'file': file_path}
    
    def _analyze_kicad_pcb(self, file_path: str) -> Dict:
        """Analyze a KiCad PCB file (limited support)"""
        try:
            from kiutils.board import Board
            
            board = Board.from_file(file_path)
            
            self.summary = {
                'file_type': 'KiCad PCB',
                'file_name': os.path.basename(file_path),
                'layers': len(board.layers) if hasattr(board, 'layers') else 0,
                'footprints': len(board.footprints) if hasattr(board, 'footprints') else 0,
                'status': 'INFO',
                'note': 'PCB layout analysis is limited. Please upload schematic files for full analysis.'
            }
            
            return self._build_report()
            
        except Exception as e:
            return {'error': str(e), 'file': file_path}
    
    def _build_report(self) -> Dict:
        """Build complete report from analysis results"""
        return {
            'analysis_type': self.summary.get('file_type', 'Unknown'),
            'timestamp': datetime.now().isoformat(),
            'summary': self.summary,
            'components': self.components,  # Make sure this is the FULL list, not formatted
            'labels': self.labels,          # Make sure this is the FULL list
            'formatted_components': self._format_components(),  # Limited for display
            'violations': self._clean_violations(),
            'present': [clean_text(p) for p in self.present],
            'simulink_report': self.simulink_report,
            'formatted_report': self.get_formatted_report()
        }
    
    def _format_components(self) -> List[Dict]:
        """Format components for JSON serialization"""
        formatted = []
        for sym in self.components[:50]:
            ref = ''
            value = ''
            for prop in sym.properties:
                if prop.key == 'Reference':
                    ref = prop.value
                if prop.key == 'Value':
                    value = prop.value
            formatted.append({
                'reference': clean_text(ref),
                'value': clean_text(value),
                'type': clean_text(sym.entryName)
            })
        return formatted
    
    def _clean_violations(self) -> List[Dict]:
        """Clean violations for PDF compatibility"""
        cleaned = []
        for v in self.violations:
            cleaned.append({
                'rule_name': clean_text(v.rule_name),
                'severity': clean_text(v.severity),
                'description': clean_text(v.description),
                'fix_suggestion': clean_text(v.fix_suggestion)
            })
        return cleaned
    
    def get_formatted_report(self) -> str:
        """Get a formatted text report - CLEAN ALL TEXT"""
        if not self.summary:
            return "No analysis run yet."
        
        lines = []
        lines.append("="*60)
        lines.append("BMS DESIGN ANALYSIS REPORT")
        lines.append("="*60)
        lines.append(f"File Type: {self.summary.get('file_type', 'Unknown')}")
        lines.append(f"File: {self.summary.get('file_name', self.summary.get('folder_path', 'N/A'))}")
        lines.append(f"Status: {self.summary.get('status', 'UNKNOWN')}")
        lines.append("")
        
        if self.summary.get('file_type') in ['KiCad Schematic', 'KiCad Hierarchical']:
            lines.append(f"Total Components: {self.summary.get('total_components', 0)}")
            lines.append(f"Total Violations: {self.summary.get('total_violations', 0)}")
            
            if self.present:
                lines.append("")
                for p in self.present:
                    lines.append(clean_text(p))
            
            if self.violations:
                lines.append("")
                lines.append("--- Violations ---")
                for v in self.violations:
                    lines.append(f"  [{clean_text(v.severity)}] {clean_text(v.rule_name)}")
                    lines.append(f"    {clean_text(v.description)}")
                    lines.append(f"    Fix: {clean_text(v.fix_suggestion)}")
                    lines.append("")
            else:
                lines.append("")
                lines.append("[OK] All rules passed!")
        
        elif self.summary.get('file_type') == 'Simulink Model':
            lines.append(f"Total Blocks: {self.summary.get('total_blocks', 0)}")
            lines.append(f"BMS Score: {self.summary.get('bms_score', 0)}/100")
            lines.append(f"Is BMS Model: {'Yes' if self.summary.get('is_bms') else 'No'}")
            lines.append("")
            lines.append("--- Algorithms Detected ---")
            for algo, found in self.summary.get('algorithms', {}).items():
                status = '[OK]' if found else '[X]'
                lines.append(f"  {status} {clean_text(algo)}")
            
            if self.summary.get('recommendations'):
                lines.append("")
                lines.append("--- Recommendations ---")
                for rec in self.summary.get('recommendations', []):
                    lines.append(f"  * {clean_text(rec)}")
        
        lines.append("")
        lines.append("="*60)
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        return "\n".join(lines)


# ============================================================
# USAGE EXAMPLE
# ============================================================

def analyze_any_file(path: str) -> Dict:
    """Analyze any file or folder automatically"""
    analyzer = BMSUnifiedAnalyzer()
    result = analyzer.analyze(path)
    
    if 'error' in result:
        print(f"Error: {result['error']}")
        return result
    
    print(analyzer.get_formatted_report())
    return result


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        path = sys.argv[1]
        analyze_any_file(path)
    else:
        print("Usage: python bms_unified_analyzer.py <file_or_folder_path>")
        print("\nExamples:")
        print("  python bms_unified_analyzer.py schematic.kicad_sch")
        print("  python bms_unified_analyzer.py model.slx")
        print("  python bms_unified_analyzer.py kicad_folder/")