// (c) 2026 and onwards The vChewing Project (LGPL v3.0 License or later).
// ====================
// This code is released under the SPDX-License-Identifier: `LGPL-3.0-or-later`.

import Foundation
import Homa
import LXAssemblyMaterials4Tests
import Shared
import Testing

import HomaSharedTestComponents
@testable import LexiconAssembly
@testable import LibVanguard
@testable import Tekkon

// Fork (zyx): user phrases whose value is an e-mail address, such as
// "mhliao@example.com" under the reading of "廖洺玄信箱".

extension LibVanguardTestsRoot.InputHandlerTests {
  @Test("IH-ZyxEmail-001 ASCII e-mail user phrase shows up as a candidate")
  func test_IH_ZyxEmail_001_ASCIIEmailUserPhraseIsCandidate() throws {
    guard let testHandler else {
      Issue.record("testHandler is nil.")
      return
    }
    clearTestPOM()
    let readings = ["ㄌㄧㄠˋ", "ㄇㄧㄥˊ", "ㄒㄩㄢˊ", "ㄒㄧㄣˋ", "ㄒㄧㄤ"]
    let joined = readings.joined(separator: "-")
    let singles = """
    ㄌㄧㄠˋ 廖 -5
    ㄇㄧㄥˊ 洺 -6
    ㄒㄩㄢˊ 玄 -5
    ㄒㄧㄣˋ 信 -5
    ㄒㄧㄤ 箱 -5
    ㄒㄧㄣˋ-ㄒㄧㄤ 信箱 -4
    """
    extractGrams(from: singles).forEach {
      testHandler.currentLM.insertTemporaryData(unigram: $0, isFiltering: false)
    }
    defer {
      testHandler.currentLM.replaceData(textData: "", for: .thePhrases, save: false)
      testHandler.currentLM.clearTemporaryData(isFiltering: false)
      testHandler.clear()
    }
    testHandler.clear()
    testHandler.prefs.fetchSuggestionsFromPerceptionOverrideModel = false
    testHandler.currentLM.syncPrefs()
    testHandler.currentLM.replaceData(
      textData: "廖洺玄 \(readings[0...2].joined(separator: "-"))\nmhliao@example.com \(joined)\n",
      for: .thePhrases,
      save: false
    )

    for reading in readings {
      #expect(throws: Never.self) { try testHandler.assembler.insertKey(reading) }
    }
    // The whole reading assembles into the e-mail, and it leads the candidates at the rear cursor.
    #expect(testHandler.assembler.assemble().values == ["mhliao@example.com"])
    testHandler.assembler.cursor = readings.count
    let atRear = testHandler.generateArrayOfCandidates().map(\.value)
    #expect(atRear.first == "mhliao@example.com")
  }
}
