const P = "C:\\Users\\you\\AppData\\Local\\Temp\\orcaslicer_model\\";
const PLATES = [
  {path:P+"plate_1.gcode", label:"Plate 1 · Christmas bauble x4 · 4h 0m · sliced 2 min ago", slot:1, sliced:Date.now()/1000-120},
  {path:P+"plate_2.gcode", label:"Plate 2 · Bauble hooks x8 · 38m · sliced 6 min ago", slot:2, sliced:Date.now()/1000-360}];
const CFG = {CXY_UID:"1234567", CXY_TOKEN:"x", CXY_NICKNAME:"JaCaL", CXY_DEVICE_ID:"k2plus01",
  PRINTER_PRESETS: JSON.stringify({"K2 Plus (workshop)":"k2plus01","K1 Max (office)":"k1max02"}), CALIBRATE:true, TIMELAPSE:false};
MOCK.onSend = m => {
  if (m.action === "ready") emit({type:"init_data", filename:"plate_1.gcode", filepath:P+"plate_1.gcode",
    preview_name:"Christmas_bauble_4h0m_0.2mm_PLA_K2Plus.gcode", plates:PLATES, config: window.SIGNED_OUT ? {} : CFG});
  if (m.action === "plate_thumb") emit({type:"plate_thumb", path:m.gcode_path, data:cover("sphere","#c94f7c",{w:200,h:150,bg1:"#2a2f36",bg2:"#1a1d22"})});
  if (m.action === "cfs_info") emit({type:"cfs_info", available:true,
    slots:[{slot:"1A",type:"PLA",name:"Red",color:"#c0392b",remaining_m:212},{slot:"1B",type:"PLA",name:"White",color:"#f2f2f2",remaining_m:9.5},
           {slot:"1C",type:"PLA",name:"Gold",color:"#d4a62a",remaining_m:180},{slot:"1D",type:"PETG",name:"Black",color:"#222222",remaining_m:95}],
    filaments:[{index:0,type:"PLA",color:"#c0392b",used_m:11.2},{index:1,type:"PLA",color:"#ffffff",used_m:12.4},{index:2,type:"PLA",color:"#d9a13a",used_m:3.1}],
    picks:{"0":"1A","1":"1B","2":"1C"}});
};
