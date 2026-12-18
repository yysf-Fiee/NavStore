// Generated from NavStore/web/offline.js.
  function* protobuf(raw) {
    let pos = 0;
    const number = () => {
      let value = 0, multiplier = 1;
      while (pos < raw.length && multiplier <= 2**63) {
        const byte = raw[pos++];
        value += (byte & 127) * multiplier;
        if (byte < 128) return value;
        multiplier *= 128;
      }
      throw new Error("PBF 字段不完整。");
    };
    while (pos < raw.length) {
      const key = number(), tag = Math.floor(key/8), wire = key%8;
      if (wire === 0) yield [tag, number()];
      else if (wire === 2) {
        const length = number();
        if (length > raw.length-pos) throw new Error("PBF 字段长度无效。");
        yield [tag, raw.subarray(pos, pos+length)];
        pos += length;
      } else if (wire === 1 || wire === 5) pos += wire === 1 ? 8 : 4;
      else throw new Error("PBF 编码类型不受支持。");
    }
  }

  function packedIntegers(raw) {
    const values = [];
    let value = 0, multiplier = 1;
    for (const byte of raw) {
      value += (byte & 127)*multiplier;
      multiplier *= 128;
      if (byte < 128) { values.push(value); value = 0; multiplier = 1; }
      else if (multiplier > 2**35) throw new Error("几何命令超出范围。");
    }
    if (multiplier !== 1) throw new Error("几何命令不完整。");
    return values;
  }

  function drawVector(ctx, raw, size) {
    let count = 0;
    ctx.fillStyle = token("map-field");
    ctx.fillRect(0, 0, size, size);
    const delta = (value) => value % 2 ? -(value+1)/2 : value/2;
    for (const [tag, layer] of protobuf(raw)) {
      if (tag !== 3 || !(layer instanceof Uint8Array)) continue;
      const info = [...protobuf(layer)];
      const layerName = new TextDecoder().decode(info.find(([key, value]) => key === 1 && value instanceof Uint8Array)?.[1]);
      const color = {water: "map-water", buildings: "map-building", roads: "map-road", pois: "map25d-point"}[layerName];
      const scale = size/(info.find(([key]) => key === 5)?.[1] || 4096);
      for (const [key, feature] of info) {
        if (key !== 2 || !(feature instanceof Uint8Array)) continue;
        const fields = new Map(protobuf(feature)), geometry = fields.get(4), type = fields.get(3);
        if (!(geometry instanceof Uint8Array) || ![1,2,3].includes(type)) continue;
        const commands = packedIntegers(geometry);
        let x = 0, y = 0, pos = 0;
        ctx.beginPath();
        while (pos < commands.length) {
          const command = commands[pos++], code = command % 8, repeats = Math.floor(command/8);
          if (code === 7 && repeats === 1) { ctx.closePath(); continue; }
          if (![1,2].includes(code) || pos+2*repeats > commands.length) throw new Error("无法解析矢量几何。");
          for (let i = 0; i < repeats; i++) {
            x += delta(commands[pos++]); y += delta(commands[pos++]);
            if (type === 1) {
              ctx.moveTo(x*scale+4, y*scale); ctx.arc(x*scale, y*scale, 4, 0, 2*Math.PI);
            } else if (code === 1) ctx.moveTo(x*scale, y*scale);
            else ctx.lineTo(x*scale, y*scale);
          }
        }
        ctx.fillStyle = token(color || (type === 1 ? "text-secondary" : "map-polygon"));
        ctx.strokeStyle = token(color || "text-secondary");
        ctx.lineWidth = color ? 1 : 2;
        if (type !== 2) ctx.fill("evenodd");
        if (type !== 1) ctx.stroke();
        count++;
      }
    }
    return count;
  }

