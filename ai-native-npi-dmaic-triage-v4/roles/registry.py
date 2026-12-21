"""Complete Plant Stamping Registry: All 5 Press/Post-Processing Lines & All 23 Plant Roles."""

from typing import Dict, List

STAMPING_LINES: Dict[str, Dict[str, object]] = {
    "blanking_line": {
        "name": "Blanking Line (Coil-Fed Shear / Laser Blanking)",
        "key_physics": [
            "Uncoiler back-tension & 11-roll precision leveler flatness",
            "Servo roll-feed pitch repeatability (+/- 0.15 mm)",
            "Shear blade clearance (6-10% of sheet thickness) & burr height (< 5% gauge)",
            "Blank camber, coil-set, magnetic belt stacker edge alignment",
        ],
        "primary_skills": ["blanking-line-ops", "plant-logistics-cranes-planning", "spc-nelson-eval"],
    },
    "tandem_line": {
        "name": "Tandem Press Line (Lead Draw + Follower Presses)",
        "key_physics": [
            "Destacker double-blank magnetic/ultrasonic sensing",
            "Multi-zone hydraulic/nitrogen die cushion force balance",
            "Crossbar/robotic inter-press automation synchronization",
            "Class-A outer-skin cosmetics (stoning, zebra-board, oil-canning, impact lines)",
        ],
        "primary_skills": ["tandem-line-ops", "stamping-formability", "pfmea-rpn-gate"],
    },
    "transfer_progressive_line": {
        "name": "Transfer & Progressive Press Line",
        "key_physics": [
            "Tri-axis servo transfer bar finger clamping & crank-angle interlocks",
            "Progression/pilot-pin pitch & carrier-strip camber control",
            "AHSS thinning one-sided Ppu & Nelson trend stability",
            "High-SPM homeline Takt vs. OEE separation & slug-pulling prevention",
        ],
        "primary_skills": ["stamping-formability", "homeline-commissioning", "spc-nelson-eval"],
    },
    "hot_stamping_laser_line": {
        "name": "Hot Stamping (PHS) & Post-Processing 3D Laser Lines",
        "key_physics": [
            "Roller-hearth austenitizing furnace (900-950 C), dew point (-10 to +5 C), AlSi diffusion layer",
            "Rapid robotic transfer (< 7.0 s) to prevent premature ferrite/bainite",
            "Water-cooled die quench (> 27 C/s) for full martensite (> 1,500 MPa / 46-52 HRC)",
            "5-axis 3D fiber laser trim/pierce: kerf, focal offset, N2/O2 pressure, HAZ micro-crack (< 50 um)",
        ],
        "primary_skills": ["hot-stamping-laser-ops", "machine-shop-cnc-materials", "pfmea-rpn-gate"],
    },
}

PLANT_ROLES: List[Dict[str, str]] = [
    {"id": "industrial_engineer", "title": "Industrial Engineer", "agent": "spc_oee_agent", "focus": "Line balancing, Takt/OEE, value-stream mapping, ergonomics"},
    {"id": "warehouse_planner", "title": "Warehouse Planner", "agent": "logistics_warehouse_cranes_agent", "focus": "Coil yard slotting, blank/rack storage, FIFO/FEFO shelf-life"},
    {"id": "layout_optimizer", "title": "Layout Optimizer", "agent": "logistics_warehouse_cranes_agent", "focus": "Press-bay flow, die-change cart lanes, scrap-chute routing, WIP buffers"},
    {"id": "scada_engineer", "title": "SCADA Engineer", "agent": "equipment_controls_scada_agent", "focus": "OPC-UA telemetry, historian drift, press/furnace/laser real-time dashboards"},
    {"id": "inventory_control_specialist", "title": "Inventory Control Specialist", "agent": "logistics_warehouse_cranes_agent", "focus": "Coil heat-lot traceability, Kanban min/max, blank/scrap reconciliation"},
    {"id": "cranes_specialist", "title": "Cranes Operations Specialist", "agent": "logistics_warehouse_cranes_agent", "focus": "Overhead crane tandem-lift paths, die-turnover rigging, load-cell safety"},
    {"id": "coil_grabber_specialist", "title": "Coil Grabber Specialist", "agent": "logistics_warehouse_cranes_agent", "focus": "Motorized coil-grabber/C-hook clamping, coil-edge dent prevention"},
    {"id": "machine_shop", "title": "Machine Shop Specialist", "agent": "machine_shop_cnc_agent", "focus": "Die spotting/blueing, TIG/laser weld build-up, surface grinding, wire-EDM"},
    {"id": "material_testing_lab_assistant", "title": "Material Testing Lab Assistant", "agent": "materials_lab_agent", "focus": "Tensile/n-value/r-value pulls, Erichsen/FLD dome tests, hardness & metallography"},
    {"id": "materials_engineer", "title": "Materials Engineer", "agent": "materials_lab_agent", "focus": "AHSS/22MnB5 metallurgy, AlSi coating diffusion, hydrogen embrittlement, mill certs"},
    {"id": "cnc_programmer", "title": "CNC Programmer", "agent": "machine_shop_cnc_agent", "focus": "5-axis hard milling, springback compensation CAD-to-CAM morphing, laser paths"},
    {"id": "production_planner", "title": "Production Planner", "agent": "planning_spares_agent", "focus": "Master press scheduling, SMED die-changeover sequencing, coil-width batching"},
    {"id": "spares_maintenance_planner", "title": "Spares & Maintenance Planner", "agent": "planning_spares_agent", "focus": "PM/PdM, critical spares (servo drives, N2 cylinders, laser optics), MTBF/MTTR"},
    {"id": "npi_launch_orchestrator", "title": "New Product Launch Executor & Orchestrator", "agent": "executive_opm_agent", "focus": "NPI/OPM phase-gate execution, homeline commissioning, tryout-to-SOP ramp"},
    {"id": "equipment_engineer", "title": "Equipment Engineer", "agent": "equipment_controls_scada_agent", "focus": "Press mechanical/hydraulic health, tonnage balance, furnace & 3D laser chillers"},
    {"id": "controls_engineer", "title": "Controls Engineer", "agent": "equipment_controls_scada_agent", "focus": "PLC/servo motion, crank-angle interlocks, safety-PLC & Class-4 laser interlocks"},
    {"id": "process_engineer", "title": "Process Engineer", "agent": "tool_die_physics_agent", "focus": "Drawbead/cushion tuning, thinning/springback root cause, quench & laser recipes"},
    {"id": "manufacturing_engineer", "title": "Manufacturing Engineer", "agent": "tool_die_physics_agent", "focus": "PFMEA, control plans, standard work, fixture datums, error-proofing (poka-yoke)"},
    {"id": "production_engineer", "title": "Production Engineer", "agent": "spc_oee_agent", "focus": "Shift scrap/downtime triage, first-off buyoff, rapid containment on press floor"},
    {"id": "quality_engineer", "title": "Quality Engineer", "agent": "quality_dimensional_vse_agent", "focus": "PPAP, 8D corrective action, containment, audit readiness, customer escapes"},
    {"id": "dimensional_engineer", "title": "Dimensional Engineer", "agent": "quality_dimensional_vse_agent", "focus": "GD&T, CMM & blue-light ATOS scanning, RPS/datum stability, Cp/Cpk/Ppk"},
    {"id": "vse", "title": "Vehicle Systems Engineer (VSE)", "agent": "quality_dimensional_vse_agent", "focus": "BIW joining/hem/weld-flange stackup, crashworthiness, vehicle-level sign-off"},
    {"id": "tool_and_die_engineer", "title": "Tool & Die Engineer", "agent": "tool_die_physics_agent", "focus": "Die design/tryout, binder spotting, recast-layer removal, trim-steel clearance"},
]


def list_all_role_names() -> List[str]:
    return [r["title"] for r in PLANT_ROLES]


def get_roles_by_agent(agent_name: str) -> List[str]:
    return [r["title"] for r in PLANT_ROLES if r["agent"] == agent_name]
