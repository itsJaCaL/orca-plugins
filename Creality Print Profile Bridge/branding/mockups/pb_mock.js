const KNOWN = {printer_model:"Creality K2 Plus", printer_variant:"0.4", printer_structure:"corexy", printer_technology:"FFF", gcode_flavor:"klipper",
  nozzle_diameter:"0.4", printable_height:"350", machine_max_speed_x:"800", machine_max_acceleration_x:"30000", retraction_length:"0.8",
  filament_type:"PLA", nozzle_temperature:"220", nozzle_temperature_initial_layer:"225", hot_plate_temp:"55", filament_max_volumetric_speed:"21",
  filament_flow_ratio:"0.98", fan_max_speed:"100", fan_min_speed:"40", layer_height:"0.2", initial_layer_print_height:"0.2", wall_loops:"3",
  filament_vendor:"Creality", filament_id:"GFL99", default_filament_colour:"#1FA37A", filament_cost:"28", filament_diameter:"1.75", filament_density:"1.24", filament_shrink:"100%", filament_shrinkage_compensation_z:"100%", enable_pressure_advance:"1", pressure_advance:"0.04",
  sparse_infill_density:"15%", sparse_infill_pattern:"gyroid", outer_wall_speed:"200", inner_wall_speed:"300", enable_support:"0", top_shell_layers:"5", bottom_shell_layers:"4"};
function mkProf(cat, name, inherits, i) {
  const values = {name, inherits}, origins = {};
  let k = 0;
  for (const sec of SCHEMA[cat] || []) for (const f of sec.fields || []) {
    const key = f[0]; if (key === "name" || key === "inherits") continue;
    values[key] = KNOWN[key] ?? (f[2] === "bool" ? (k % 3 ? "1" : "0") : f[2] === "gcode" ? "; " + key + "\nM400" : String(((k * 37 + i * 11) % 90) + 10));
    origins[key] = (k + i) % 3 === 1 ? "orca" : "creality"; k++;
  }
  origins.name = origins.inherits = "creality";
  return {name, inherits, values, origins};
}
MOCK.onSend = m => {
  if (m.action !== "ready" && m.action !== "scan_folder") return;
  emit({type:"scan_result", sourceDir:"C:\\Users\\you\\AppData\\Roaming\\Creality\\Creality Print\\7.0\\user\\1234567",
    targetDir:"C:\\Users\\you\\AppData\\Roaming\\OrcaSlicer\\user\\default",
    profiles:{
      machine:[mkProf("machine","K2 Plus 0.4 nozzle - mine","Creality K2 Plus 0.4 nozzle",0), mkProf("machine","K1 Max 0.6 nozzle","Creality K1 Max 0.6 nozzle",1)],
      filament:[mkProf("filament","Hyper PLA - tuned","Hyper PLA @K2-all",0), mkProf("filament","CR-PETG black","Generic PETG @K2-all",1), mkProf("filament","Silk PLA gold","Generic PLA Silk",2)],
      process:[mkProf("process","0.20mm Standard - strong","0.20mm Standard @Creality K2 Plus",0), mkProf("process","0.12mm Fine minis","0.12mm Fine @Creality K2 Plus",1)]},
    report:[{category:"process",field:"wall_count → wall_loops",status:"Converted to Orca",detail:"Same meaning, Orca name."},
            {category:"filament",field:"flush_volumes_matrix",status:"Converted to Orca",detail:"Mapped to flush_volumes_matrix per extruder."},
            {category:"machine",field:"auxiliary_fan",status:"Converted to Orca",detail:"Creality side fan → aux fan."},
            {category:"process",field:"infill_pattern: honeycomb2",status:"Converted to Orca",detail:"Becomes honeycomb."},
            {category:"filament",field:"filament_scarf_seam",status:"Kept",detail:"Same name in both."},
            {category:"machine",field:"printer_settings_id",status:"Kept",detail:"Renamed to your preset name."},
            {category:"process",field:"cr_smart_retract",status:"Skipped",detail:"Creality-only, no Orca setting."}]});
};
