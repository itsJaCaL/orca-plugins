const EVENTS = ["app_started","project_loaded","object_added","object_moved","object_removed","plate_changed","preset_changed","slicing_started","slicing_finished","gcode_exported","print_sent","app_closing"];
const STEPS = ["before_slice","layer_generated","gcode_generated","before_export","after_export"];
const now = Date.now()/1000;
const OV = {type:"overview",
  orca:{app_info:{value:{version:"2.3.1", build:"2026-12-02", mode:"Advanced", language:"en_AU"}}, data_folder:"C:\\Users\\you\\AppData\\Roaming\\OrcaSlicer",
    plugin_storage:{value:"C:\\Users\\you\\AppData\\Roaming\\OrcaSlicer\\plugin_data\\mega_debugger"},
    gl_info:{value:{vendor:"NVIDIA Corporation", renderer:"GeForce RTX 3060", version:"4.6"}},
    selected_printer:{value:{name:"Creality K2 Plus 0.4 nozzle", host_type:"creality_cloud", online:true}},
    capability_types:[{type:"PAGES",available:true,path:"orca.pages.PagesPluginCapabilityBase"},{type:"PIPELINE",available:true,path:"orca.pipeline.PipelinePluginCapabilityBase"},
      {type:"LIFECYCLE",available:true,path:"orca.lifecycle.LifecyclePluginCapabilityBase"},{type:"PRINTER_AGENT",available:true,path:"orca.printer_agent.PrinterAgentBase"},{type:"DOCK",available:false,path:"orca.dock.DockPluginCapabilityBase"}],
    notification_levels:["info","warning","error","success"], lifecycle_events:EVENTS, pipeline_steps:STEPS},
  python:{version:"3.12.7 (main)", platform:"Windows-11-10.0.26300", executable:"C:\\Program Files\\OrcaSlicer\\python\\python.exe", modules_loaded:412, path:["C:\\Program Files\\OrcaSlicer\\python\\Lib","C:\\Users\\you\\AppData\\Roaming\\OrcaSlicer\\plugins"]},
  plugins:[{plugin:"Mega Debugger",version:"1.4.0",file:"Orca_Mega_Debugger_any_any.py",capabilities:[{type:"PAGES",class:"MegaDebuggerPage"},{type:"PIPELINE",class:"PipelineProbe"},{type:"LIFECYCLE",class:"EventTap"}]},
    {plugin:"Local Model Library",version:"1.5.0",file:"Local_Model_Library_any_any.py",capabilities:[{type:"PAGES",class:"LocalModelLibraryPage"}]},
    {plugin:"Dynamic Flow Temp",version:"1.4.3",file:"Dynamic_Flow_Temp_any_any.py",capabilities:[{type:"PAGES",class:"FlowTempTab"},{type:"PIPELINE",class:"FlowTempAdjuster"}]},
    {plugin:"Cloud Uploader for Creality",version:"1.8.0",file:"creality_cloud_direct_uploader_any_any.py",capabilities:[{type:"PAGES",class:"UploaderPage"}]}],
  threads:[{name:"MainThread"},{name:"orca-bridge",daemon:true},{name:"lml-scan",daemon:true}]};
let polled = false;
MOCK.onSend = m => {
  const r = o => emit(Object.assign({req:m.req}, o));
  if (m.action === "ready") { emit({type:"config", version:"1.4.0", config_keys:["layer_height","nozzle_temperature","printer_model"], probe_keys:["layer_height"]}); emit(OV); }
  else if (m.action === "overview") r(OV);
  else if (m.action === "poll") {
    const ev = polled ? [] : [
      {seq:1,t:now-40,event:"project_loaded",ctx:{path:"D:\\3D Prints\\BinGlow\\hex_bins.3mf"}},
      {seq:2,t:now-31,event:"object_added",ctx:{object:"Hex bin 60 mm", plate:1, size_mm:[60,52,34]}},
      {seq:3,t:now-22,event:"object_moved",ctx:{object:"Hex bin 60 mm", to:[128,128,0]}},
      {seq:4,t:now-12,event:"slicing_started",ctx:{plate:1}},
      {seq:5,t:now-9,event:"slicing_finished",ctx:{plate:1, print_time_s:6720, weight_g:38.4}},
      {seq:6,t:now-3,event:"gcode_exported",ctx:{path:"D:\\Exports\\Hex_bin_60mm.gcode", size_bytes:4128930}}];
    polled = true;
    r({type:"poll", events:ev, event_counts:{project_loaded:1,object_added:1,object_moved:1,slicing_started:1,slicing_finished:1,gcode_exported:1}, pipeline:[]});
  }
  else if (m.action === "log") r({type:"log", file:"C:\\Users\\you\\AppData\\Roaming\\OrcaSlicer\\log\\debug_Sat_Dec_14.log", matched:4, lines:[
    "[2026-12-14 09:41:02] [AUDIT] block path=C:\\Users\\you\\Documents\\Secret plugin=Listing Exporter op=read",
    "[2026-12-14 09:41:02] [AUDIT] block path=C:\\Windows\\System32 plugin=Local Model Library op=list",
    "[2026-12-14 09:43:17] [error] plugin Dynamic Flow Temp: KeyError 'filament_max_volumetric_speed' (line 412)",
    "[2026-12-14 09:44:55] [AUDIT] block path=D:\\Backups plugin=Local Model Library op=list"]});
  else r({type:"ok"});
};
