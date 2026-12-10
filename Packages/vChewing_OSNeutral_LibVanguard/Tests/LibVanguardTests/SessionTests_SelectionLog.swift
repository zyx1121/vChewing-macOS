// (c) 2022 and onwards The vChewing Project (LGPL v3.0 License or later).
// ====================
// This code is released under the SPDX-License-Identifier: `LGPL-3.0-or-later`.

import Foundation
import Homa
import Shared
import Testing

@testable import LexiconAssembly
@testable import LibVanguard

// 本機選字記錄：顯式選字寫入一行、安全輸入與關閉開關時不寫入。

// MARK: - SS.SelectionLog

extension LibVanguardTestsRoot.InputHandlerTests.Session {
  private func runSelectionLogScenario(
    secure: Bool, enabled: Bool, target: String = "雜"
  ) throws -> (records: [SelectionLog.Record], pickedIndex: Int, shownBefore: String) {
    let logURL = FileManager.default.temporaryDirectory
      .appendingPathComponent("vChewingSelectionLogTest-\(UUID().uuidString)")
      .appendingPathComponent("selection-log.jsonl")
    defer { try? FileManager.default.removeItem(at: logURL.deletingLastPathComponent()) }
    let grams: [Homa.Gram] = [
      .init(keyArray: ["ㄗㄚˊ"], value: "咱", score: -1),
      .init(keyArray: ["ㄗㄚˊ"], value: "雜", score: -2),
    ]
    grams.forEach { testHandler.currentLM.insertTemporaryData(unigram: $0, isFiltering: false) }
    defer {
      testHandler.currentLM.clearTemporaryData(isFiltering: false)
      testHandler.clear()
      testClientProxy.clear()
    }
    clearTestPOM()
    testHandler.clear()
    testSession.host.selectionLogURL = { logURL }
    testSession.host.isSecureEventInputEnabled = { secure }
    testHandler.prefs.logCandidateSelectionsLocally = enabled
    testHandler.prefs.fetchSuggestionsFromPerceptionOverrideModel = false
    testHandler.prefs.useSCPCTypingMode = true
    testSession.resetInputHandler(forceComposerCleanup: true)

    #expect(throws: Never.self) { try testHandler.assembler.insertKey("ㄗㄚˊ") }
    testSession.switchState(testHandler.generateStateOfCandidates())
    let shownBefore = testHandler.assembler.assembledSentence.values.joined()
    let wanted = target.isEmpty ? shownBefore : target
    guard let targetIndex = testSession.state.candidates.firstIndex(where: { $0.value == wanted }) else {
      Issue.record("Missing target candidate: \(wanted)")
      return ([], -1, shownBefore)
    }
    testSession.candidatePairSelectionConfirmed(at: targetIndex)
    #expect(testClientProxy.toString() == wanted)

    guard let content = try? String(contentsOf: logURL, encoding: .utf8) else { return ([], targetIndex, shownBefore) }
    let decoder = JSONDecoder()
    let records = try content.split(separator: "\n").map {
      try decoder.decode(SelectionLog.Record.self, from: Data($0.utf8))
    }
    return (records, targetIndex, shownBefore)
  }

  @Test("SS-SelectionLog-001 Explicit pick appends one record")
  func test_SS_SelectionLog_001_ExplicitPickAppendsOneRecord() throws {
    let (records, pickedIndex, shownBefore) = try runSelectionLogScenario(secure: false, enabled: true)
    #expect(records.count == 1)
    guard let record = records.first else { return }
    #expect(record.reading == "ㄗㄚˊ")
    #expect(record.value == "雜")
    #expect(record.rank == pickedIndex)
    #expect(record.total >= 2)
    #expect(record.mode == "cht")
    #expect(record.changed == (shownBefore != "雜"))
  }

  @Test("SS-SelectionLog-002 Secure input writes nothing")
  func test_SS_SelectionLog_002_SecureInputWritesNothing() throws {
    let records = try runSelectionLogScenario(secure: true, enabled: true).records
    #expect(records.isEmpty)
  }

  @Test("SS-SelectionLog-003 Disabled switch writes nothing")
  func test_SS_SelectionLog_003_DisabledSwitchWritesNothing() throws {
    let records = try runSelectionLogScenario(secure: false, enabled: false).records
    #expect(records.isEmpty)
  }

  @Test("SS-SelectionLog-004 Picking the shown candidate is not a change")
  func test_SS_SelectionLog_004_PickingShownCandidateIsNotAChange() throws {
    let (records, _, _) = try runSelectionLogScenario(secure: false, enabled: true, target: "")
    #expect(records.count == 1)
    #expect(records.first?.changed == false)
  }
}
