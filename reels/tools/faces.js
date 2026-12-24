// Local face detection with Apple Vision (macOS only). Usage: osascript -l JavaScript faces.js a.jpg [b.jpg ...]
// Prints JSON: {"a.jpg": [{x, y, w, h, conf}], ...} with x, y, w, h as fractions of the image, y measured from the top.
ObjC.import('Foundation'); ObjC.import('Vision');
function run(argv) {
  const out = {};
  for (const path of argv) {
    const url = $.NSURL.fileURLWithPath(path);
    const handler = $.VNImageRequestHandler.alloc.initWithURLOptions(url, $({}));
    const req = $.VNDetectFaceRectanglesRequest.alloc.init;
    const err = Ref();
    const faces = [];
    if (handler.performRequestsError($([req]), err)) {
      const res = req.results;
      for (let i = 0; i < res.count; i++) {
        const o = res.objectAtIndex(i);
        const b = o.boundingBox;
        faces.push({x: b.origin.x, y: 1 - b.origin.y - b.size.height, w: b.size.width, h: b.size.height, conf: o.confidence});
      }
    }
    out[path] = faces;
  }
  return JSON.stringify(out);
}
