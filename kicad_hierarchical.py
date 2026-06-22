import os
from kiutils.schematic import Schematic
from collections import Counter
from dataclasses import dataclass
from typing import List

def load_all_kicad_schematics(folder_path="kicad"):
    """Load all .kicad_sch files from folder and subfolders"""
    sch_files = []
    for root, dirs, files in os.walk(folder_path):
        for file in files:
            if file.endswith('.kicad_sch') or file.endswith('.sch'):
                sch_files.append(os.path.join(root, file))
    
    if not sch_files:
        return [], [], []
    
    all_components = []
    all_labels = []
    
    for sch_file in sch_files:
        try:
            sch = Schematic.from_file(sch_file)
            comp_count = len(sch.schematicSymbols)
            label_count = len(sch.globalLabels)
            all_components.extend(sch.schematicSymbols)
            all_labels.extend(sch.globalLabels)
        except Exception as e:
            # Silently skip errors - no print statements
            pass
    
    return all_components, all_labels, sch_files


@dataclass
class RuleViolation:
    rule_name: str
    severity: str
    description: str
    fix_suggestion: str

class BMSRuleChecker:
    def __init__(self, components, labels, files):
        self.components = components
        self.labels = labels
        self.files = files
        self.violations = []
        self.present = []
        
    def check_can_transceiver(self):
        """Check for CAN or alternative communication"""
        has_can = any('CAN' in sym.entryName.upper() for sym in self.components)
        has_uart = any('UART' in sym.entryName.upper() or 'RS485' in sym.entryName.upper() 
                       for sym in self.components)
        has_esp = any('ESP32' in sym.entryName for sym in self.components)
        
        if not has_can and not has_uart and not has_esp:
            self.violations.append(RuleViolation(
                rule_name="COMMUNICATION_INTERFACE",
                severity="HIGH",
                description="No communication interface (CAN, UART, or RS485) found.",
                fix_suggestion="Add CAN transceiver (PCA82C251) or UART interface."
            ))
        else:
            self.present.append(f"Communication interface found (CAN: {has_can}, UART: {has_uart}, ESP: {has_esp})")
    
    def check_usb_programming(self):
        has_usb = any('USB' in sym.entryName.upper() for sym in self.components)
        if not has_usb:
            self.violations.append(RuleViolation(
                rule_name="PROGRAMMING_INTERFACE",
                severity="MEDIUM",
                description="No USB/programming connector found.",
                fix_suggestion="Add USB-MINI-B or USB-C connector for firmware updates and debugging."
            ))
        else:
            self.present.append("USB programming found.")

    def check_clock_source(self):
        has_crystal = any(sym.entryName == 'CRYSTAL' for sym in self.components)
        has_esp = any('ESP32' in sym.entryName for sym in self.components)
        
        if not has_crystal and not has_esp:
            self.violations.append(RuleViolation(
                rule_name="CLOCK_SOURCE",
                severity="MEDIUM",
                description="No crystal oscillator found. Microcontroller may lack stable clock.",
                fix_suggestion="Add 16MHz or 8MHz crystal, or use MCU with internal oscillator."
            ))
        else:
            self.present.append(f"Clock source found (Crystal: {has_crystal}, ESP32: {has_esp})")
    
    def check_power_rails(self):
        power_labels = [str(label.text) for label in self.labels]
        has_3v3 = any('3.3V' in label or '3V3' in label for label in power_labels)
        has_5v = any('5V' in label for label in power_labels)
        has_reg = any('REG' in sym.entryName.upper() or 'LDO' in sym.entryName.upper() 
                     or 'TPS' in sym.entryName or 'LM' in sym.entryName
                     for sym in self.components)
        
        if not has_3v3 and not has_5v and not has_reg:
            self.violations.append(RuleViolation(
                rule_name="POWER_RAILS",
                severity="CRITICAL",
                description="No power rails (3.3V or 5V) defined.",
                fix_suggestion="Add voltage regulator (e.g., LM1117-3.3, TPS563201)."
            ))
        else:
            self.present.append(f"Power rails found (3.3V: {has_3v3}, 5V: {has_5v}, Regulator: {has_reg})")

    def check_ground(self):
        has_gnd = any(sym.entryName == 'GND' for sym in self.components)
        if not has_gnd:
            self.violations.append(RuleViolation(
                rule_name="GROUND",
                severity="CRITICAL",
                description="No ground symbols found.",
                fix_suggestion="Add GND symbols and ensure all components reference ground."
            ))
        else:
            self.present.append("Grounding is present.")

    def check_optocouplers(self):
        has_optos = any('CNY17' in sym.entryName or 'OPTO' in sym.entryName.upper() 
                        for sym in self.components)
        if has_optos:
            self.present.append("Optocouplers found for isolation.")

    def check_cell_balancing_resistors(self):
        balancing_resistors = []
        for sym in self.components:
            if sym.entryName == 'R' or 'RES' in sym.entryName.upper():
                for prop in sym.properties:
                    if prop.key == 'Value' and prop.value:
                        value = str(prop.value).lower()
                        if any(val in value for val in ['47', '68', '100', '220', '330']):
                            balancing_resistors.append(sym)
        
        if len(balancing_resistors) < 3:
            self.violations.append(RuleViolation(
                rule_name="CELL_BALANCING_RESISTORS",
                severity="HIGH",
                description=f"Found only {len(balancing_resistors)} balancing resistors.",
                fix_suggestion="Add balancing resistors (47-100Ω) for each cell."
            ))
        else:
            self.present.append(f"Found {len(balancing_resistors)} balancing resistors")
    
    def check_battery_monitor_ic(self):
        bm_ics = ['BQ76940', 'BQ76930', 'BQ76952', 'BQ76PL536', 'LTC6804', 
                  'MAX17853', 'ISL94216', 'MC33771', 'BQ34Z100']
        found_ic = None
        for sym in self.components:
            for ic in bm_ics:
                if ic.lower() in sym.entryName.lower():
                    found_ic = ic
                    break
            if found_ic:
                break
        
        if not found_ic:
            self.violations.append(RuleViolation(
                rule_name="BATTERY_MONITOR_IC",
                severity="CRITICAL",
                description="No battery monitoring IC found.",
                fix_suggestion="Add BQ76940, BQ76952, LTC6804, or similar."
            ))
        else:
            self.present.append(f"Battery monitor IC found: {found_ic}")
    
    def check_current_sense_circuit(self):
        has_current = any('INA' in sym.entryName or 'SHUNT' in sym.entryName.upper() 
                         or 'CURRENT' in sym.entryName.upper()
                         for sym in self.components)
        has_shunt = False
        for sym in self.components:
            if sym.entryName == 'R' or 'RES' in sym.entryName.upper():
                for prop in sym.properties:
                    if prop.key == 'Value' and prop.value:
                        value = str(prop.value).lower()
                        if 'm' in value or '0.00' in value or '0.0' in value:
                            has_shunt = True
        
        if not has_current and not has_shunt:
            self.violations.append(RuleViolation(
                rule_name="CURRENT_SENSING",
                severity="HIGH",
                description="No current sensing circuit detected.",
                fix_suggestion="Add INA240, INA199, or shunt resistor."
            ))
        else:
            self.present.append(f"Current sensing found (IC: {has_current}, Shunt: {has_shunt})")
    
    def check_temperature_sensing(self):
        has_temp = any('NTC' in sym.entryName.upper() or 'TEMP' in sym.entryName.upper()
                      or 'THERMISTOR' in sym.entryName.upper()
                      for sym in self.components)
        has_ntc = any('R_NTC' in sym.entryName for sym in self.components)
        
        if not has_temp and not has_ntc:
            self.violations.append(RuleViolation(
                rule_name="TEMPERATURE_SENSING",
                severity="MEDIUM",
                description="No temperature sensors found.",
                fix_suggestion="Add NTC thermistors (10kΩ) near battery cells."
            ))
        else:
            self.present.append(f"Temperature sensing found (NTC: {has_ntc})")
    
    def check_protection_fets(self):
        fet_keywords = ['CSD18532', 'IRFZ44', 'IRLZ44', 'MOSFET', 'AUIRF', 
                       'SI7322', 'BSC028N', 'Q_NMOS']
        found_fets = []
        for sym in self.components:
            for fet in fet_keywords:
                if fet.lower() in sym.entryName.lower():
                    found_fets.append(sym.entryName)
                    break
        
        if len(found_fets) < 2:
            q_symbols = [sym for sym in self.components if sym.entryName.startswith('Q_')]
            if len(q_symbols) >= 2:
                found_fets.extend([sym.entryName for sym in q_symbols])
        
        if len(found_fets) < 2:
            self.violations.append(RuleViolation(
                rule_name="PROTECTION_FETS",
                severity="CRITICAL",
                description=f"Found only {len(found_fets)} FET(s).",
                fix_suggestion="Add back-to-back MOSFETs for charge/discharge control."
            ))
        else:
            self.present.append(f"Found {len(found_fets)} protection FET(s)")

    def run_all_checks(self):
        self.check_can_transceiver()
        self.check_usb_programming()
        self.check_clock_source()
        self.check_power_rails()
        self.check_ground()
        self.check_optocouplers()
        self.check_cell_balancing_resistors()
        self.check_battery_monitor_ic()
        self.check_current_sense_circuit()
        self.check_temperature_sensing()
        self.check_protection_fets()
        return self.violations
    
    def generate_report(self):
        self.run_all_checks()
        
        # Build report data (no print statements)
        report = {
            'files': self.files,
            'present': self.present,
            'violations': [{'rule_name': v.rule_name, 'severity': v.severity,
                           'description': v.description, 'fix_suggestion': v.fix_suggestion} 
                          for v in self.violations],
            'total_violations': len(self.violations),
            'total_files': len(self.files),
            'total_components': len(self.components)
        }
        
        return report