import os
import kiutils
from kiutils.schematic import Schematic
from dataclasses import dataclass
from typing import List


@dataclass
class RuleViolation:
    rule_name: str
    severity: str # CRITICAL, HIGH, MEDIUM, LOW
    description: str
    fix_suggestion: str

class BMSRuleChecker:
    def __init__(self, schematic_path: str):
        self.sch = Schematic.from_file(schematic_path)
        self.violations: List[RuleViolation] = []
        self.present=[]
    
    def check_can_transceiver(self):
        """Check for CAN or alternative communication"""
        has_can = any('CAN' in sym.entryName.upper() for sym in self.sch.schematicSymbols)
        has_uart = any('UART' in sym.entryName.upper() or 'RS485' in sym.entryName.upper() 
                       for sym in self.sch.schematicSymbols)
        # ESP32-C3 has built-in UART
        has_esp = any('ESP32' in sym.entryName for sym in self.sch.schematicSymbols)
        
        if not has_can and not has_uart and not has_esp:
            self.violations.append(RuleViolation(
                rule_name="COMMUNICATION_INTERFACE",
                severity="HIGH",
                description="No communication interface (CAN, UART, or RS485) found.",
                fix_suggestion="Add CAN transceiver (PCA82C251) or UART interface."
            ))
    
    def check_usb_programming(self):
        """Rule: BMS should have USB or programming interface"""
        has_usb = any('USB' in sym.entryName.upper() for sym in self.sch.schematicSymbols)
        if not has_usb:
            self.violations.append(RuleViolation(
                rule_name="PROGRAMMING_INTERFACE",
                severity="MEDIUM",
                description="No USB/programming connector found.",
                fix_suggestion="Add USB-MINI-B or USB-C connector for firmware updates and debugging."
            ))
        else:
            self.present.append(f"✅ USB programming found")
    
    def check_clock_source(self):
        """Check for crystal or internal oscillator"""
        has_crystal = any(sym.entryName == 'CRYSTAL' for sym in self.sch.schematicSymbols)
        has_esp = any('ESP32' in sym.entryName for sym in self.sch.schematicSymbols)
        
        if not has_crystal and not has_esp:
            self.violations.append(RuleViolation(
                rule_name="CLOCK_SOURCE",
                severity="MEDIUM",
                description="No crystal oscillator found. Microcontroller may lack stable clock.",
                fix_suggestion="Add 16MHz or 8MHz crystal, or use MCU with internal oscillator."
            ))
        else:
            self.present.append(f"✅ Clock source found (Crystal: {has_crystal}, ESP32: {has_esp})")
    
    def check_power_rails(self):
        """Check for power rails (3.3V or 5V)"""
        power_labels = [str(label.text) for label in self.sch.globalLabels]
        # Also check component values for power regulators
        has_3v3 = any('3.3V' in label or '3V3' in label for label in power_labels)
        has_5v = any('5V' in label for label in power_labels)
        
        # Check for voltage regulators
        has_reg = any('REG' in sym.entryName.upper() or 'LDO' in sym.entryName.upper() 
                     or 'TPS' in sym.entryName or 'LM' in sym.entryName
                     for sym in self.sch.schematicSymbols)
        
        if not has_3v3 and not has_5v and not has_reg:
            self.violations.append(RuleViolation(
                rule_name="POWER_RAILS",
                severity="CRITICAL",
                description="No power rails (3.3V or 5V) defined.",
                fix_suggestion="Add voltage regulator (e.g., LM1117-3.3, TPS563201)."
            ))
        else:
            self.present.append(f"✅ Power rails found (3.3V: {has_3v3}, 5V: {has_5v}, Regulator: {has_reg})")
    
    def check_ground(self):
        """Rule: Ground must be present"""
        has_gnd = any(sym.entryName == 'GND' for sym in self.sch.schematicSymbols)
        if not has_gnd:
            self.violations.append(RuleViolation(
                rule_name="GROUND",
                severity="CRITICAL",
                description="No ground symbols found.",
                fix_suggestion="Add GND symbols and ensure all components reference ground."
            ))
        else:
            self.present.append(f"✅ Ground is found")
    
    def check_optocouplers(self):
        """Rule: Isolation recommended for battery monitoring"""
        has_optos = any('CNY17' in sym.entryName or 'OPTO' in sym.entryName.upper() 
                        for sym in self.sch.schematicSymbols)
        if has_optos:
            # This is good – report as info, not violation
            self.present.append("✅ Good: Optocouplers found for isolation.")
        else:
            self.violations.append(RuleViolation(
                rule_name="OPTO_COUPLERS",
                severity="MEDIUM",
                description="No optocouplers found.",
                fix_suggestion="Add optocouplers for better isolation."
            ))

    def check_cell_balancing_resistors(self):
        """Check for balancing resistors"""
        balancing_resistors = []
        for sym in self.sch.schematicSymbols:
            # Check if it's a resistor with balancing value
            if sym.entryName == 'R' or 'RES' in sym.entryName.upper():
                for prop in sym.properties:
                    if prop.key == 'Value' and prop.value:
                        value = str(prop.value).lower()
                        # Balancing resistors: 47Ω, 68Ω, 100Ω, 220Ω, 330Ω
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
            self.present.append(f"✅ Found {len(balancing_resistors)} balancing resistors")

    def check_battery_monitor_ic(self):
        """Check for battery monitoring IC (including BQ76952)"""
        bm_ics = ['BQ76940', 'BQ76930', 'BQ76952', 'BQ76PL536', 'LTC6804', 
                  'MAX17853', 'ISL94216', 'MC33771', 'BQ34Z100']
        found_ic = None
        for sym in self.sch.schematicSymbols:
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
            self.present.append(f"✅ Battery monitor IC found: {found_ic}")

    def check_current_sense_circuit(self):
        """Check for current sensing"""
        has_current = any('INA' in sym.entryName or 'SHUNT' in sym.entryName.upper() 
                         or 'CURRENT' in sym.entryName.upper()
                         for sym in self.sch.schematicSymbols)
        
        # Also check for current sense resistor values (very low resistance)
        has_shunt = False
        for sym in self.sch.schematicSymbols:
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
            self.present.append(f"✅ Current sensing found (IC: {has_current}, Shunt: {has_shunt})")

    def check_temperature_sensing(self):
        """Check for temperature sensors"""
        has_temp = any('NTC' in sym.entryName.upper() or 'TEMP' in sym.entryName.upper()
                      or 'THERMISTOR' in sym.entryName.upper()
                      for sym in self.sch.schematicSymbols)
        
        # Check for R_NTC specifically
        has_ntc = any('R_NTC' in sym.entryName for sym in self.sch.schematicSymbols)
        
        if not has_temp and not has_ntc:
            self.violations.append(RuleViolation(
                rule_name="TEMPERATURE_SENSING",
                severity="MEDIUM",
                description="No temperature sensors found.",
                fix_suggestion="Add NTC thermistors (10kΩ) near battery cells."
            ))
        else:
            self.present.append(f"✅ Temperature sensing found (NTC: {has_ntc})")
    
    def check_protection_fets(self):
        """Check for protection FETs"""
        fet_keywords = ['CSD18532', 'IRFZ44', 'IRLZ44', 'MOSFET', 'AUIRF', 
                       'SI7322', 'BSC028N', 'Q_NMOS']
        found_fets = []
        for sym in self.sch.schematicSymbols:
            for fet in fet_keywords:
                if fet.lower() in sym.entryName.lower():
                    found_fets.append(sym.entryName)
                    break
        
        if len(found_fets) < 2:
            # Check for any FET symbols (Q_ prefix)
            q_symbols = [sym for sym in self.sch.schematicSymbols if sym.entryName.startswith('Q_')]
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
            self.present.append(f"✅ Found {len(found_fets)} protection FET(s): {found_fets[:3]}")           
    
    def run_all_checks(self):
        """Execute all rules and generate report"""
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
        """Generate formatted report"""
        violations = self.run_all_checks()
        
        print("\n" + "="*60)
        print("BMS DESIGN REVIEW REPORT")
        print("="*60)

        if self.present:
            print('\n')
            for p in self.present:
                print(p)

        if not violations:
            print("\n✅ No violations found. Design passes basic checks.")
        else:
            print(f"\n⚠️ {len(violations)} violation(s) found:\n")
            for v in violations:
                print(f"🔴 [{v.severity}] {v.rule_name}")
                print(f"   Issue: {v.description}")
                print(f"   Fix: {v.fix_suggestion}\n")
        
        return violations

