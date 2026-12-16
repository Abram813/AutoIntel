import Foundation
import Vision
import ImageIO

struct OCRLine: Codable {
    let text: String
    let x: Double
    let y: Double
    let width: Double
    let height: Double
    let confidence: Float
}

// Input is one bounded image from stdin. No network, disk image, or user credentials.
func recognize() throws -> [OCRLine] {
    let data = FileHandle.standardInput.readDataToEndOfFile()
    guard data.count <= 1_500_000,
          let source = CGImageSourceCreateWithData(data as CFData, nil),
          let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
          let w = props[kCGImagePropertyPixelWidth] as? Int,
          let h = props[kCGImagePropertyPixelHeight] as? Int,
          w > 0, h > 0, w <= 4096, h <= 4096, w * h <= 16_000_000 else {
        throw NSError(domain: "AutoIntelOCR", code: 1)
    }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = false // preserve VINs and numeric specifications
    let handler = VNImageRequestHandler(data: data, options: [:])
    try handler.perform([request])
    let observations = request.results ?? []
    return observations.prefix(256).compactMap { observation in
        guard let candidate = observation.topCandidates(1).first else { return nil }
        let box = observation.boundingBox
        return OCRLine(text: String(candidate.string.prefix(1000)), x: box.minX, y: 1 - box.maxY, width: box.width, height: box.height, confidence: candidate.confidence)
    }
}

do {
    let result = try recognize()
    let encoded = try JSONEncoder().encode(result)
    FileHandle.standardOutput.write(encoded)
} catch {
    // Never echo screenshot text or native framework details to server logs.
    FileHandle.standardError.write(Data("Local OCR could not read the image.\n".utf8))
    exit(1)
}
