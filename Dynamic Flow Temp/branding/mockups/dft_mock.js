const ST = {settings:{TEMP_MODE:"filament", MAX_TEMP:260, MAX_BOOST:40, MAX_DROP:10, BASE_FLOW:15, MAX_FLOW:0, MIN_FLOW:2, WINDOW_SIZE:0.5,
    LOOKAHEAD_HEAT:2, LOOKAHEAD_COOL:4.5, PEAK_HOLD:10, DEADBAND:1,
    MATERIALS:[{name:"PLA Silk", MAX_BOOST:15, MAX_FLOW:12}, {name:"PETG", MAX_BOOST:30, MAX_DROP:5, BASE_FLOW:10}, {name:"PLA-CF", MAX_BOOST:25, PEAK_HOLD:15}]},
  defaults:{MAX_TEMP:260, MAX_BOOST:40, MAX_DROP:0, BASE_FLOW:15, MAX_FLOW:0, MIN_FLOW:2, WINDOW_SIZE:0.5, LOOKAHEAD_HEAT:2, LOOKAHEAD_COOL:4.5, PEAK_HOLD:10, DEADBAND:1},
  filaments:[{name:"Hyper PLA - tuned", type:"PLA"}, {name:"Bambu PLA Silk Gold", type:"PLA"}],
  process:{name:"0.20mm Standard @Creality K2 Plus", active:true},
  last_run:{when:"Today 14:02", count:1843, min:214, max:248, filament:"Hyper PLA - tuned", row:"", base:220, max_temp:260, seconds:1.9, mb:38.4},
  check:{when:"just now", count:1902, min:212, max:251, filament:"Hyper PLA - tuned", row:"", base:220, max_temp:260, seconds:2.1, mb:41.0}};
MOCK.onSend = m => { if (m.action === "load") emit(Object.assign({type:"state"}, ST)); };
