class MissionStatus {
  const MissionStatus({
    required this.stage,
    required this.running,
    required this.paused,
    required this.active,
    required this.terminal,
    required this.fileName,
    required this.currentSegment,
    required this.completedSegments,
    required this.totalSegments,
    required this.error,
    required this.planGeneration,
    required this.prepared,
    required this.preparedFile,
    required this.preparedGeneration,
  });

  static const terminalStages = {'completed', 'failed', 'cancelled'};

  factory MissionStatus.fromStatus(Map<String, dynamic> status) {
    final nested = status['mission'];
    final mission = nested is Map
        ? Map<String, dynamic>.from(nested)
        : const <String, dynamic>{};
    final stage = (mission['stage'] ?? status['mission_stage'] ?? 'idle')
        .toString()
        .trim()
        .toLowerCase();
    final terminal = mission['terminal'] is bool
        ? mission['terminal'] == true
        : terminalStages.contains(stage);
    final rawRunning = mission['running'] is bool
        ? mission['running'] == true
        : status['mission_running'] == true;
    final active = mission['active'] is bool
        ? mission['active'] == true && !terminal
        : rawRunning && !terminal;
    final rawPaused = mission['paused'] is bool
        ? mission['paused'] == true
        : status['mission_paused'] == true;
    final planGeneration =
        ((mission['plan_generation'] ?? status['mission_plan_generation'])
                as num?)
            ?.toInt() ??
        0;
    final preparedFile =
        (mission['prepared_file'] ?? status['mission_prepared_file'] ?? '')
            .toString();
    final preparedGeneration =
        ((mission['prepared_generation'] ??
                    status['mission_prepared_generation'])
                as num?)
            ?.toInt() ??
        planGeneration;
    final hasPreparedFlag =
        mission.containsKey('prepared') ||
        status.containsKey('mission_prepared');
    final fileName = (mission['file_name'] ?? status['mission_file'] ?? '')
        .toString();
    final totalSegments =
        ((mission['total_segments'] ?? status['mission_total']) as num?)
            ?.toInt() ??
        0;
    final prepared = hasPreparedFlag
        ? (mission['prepared'] ?? status['mission_prepared']) == true
        : stage == 'ready' && fileName.isNotEmpty && totalSegments > 0;

    return MissionStatus(
      stage: stage.isEmpty ? 'idle' : stage,
      running: active,
      paused: rawPaused && active,
      active: active,
      terminal: terminal,
      fileName: fileName,
      currentSegment: terminal
          ? null
          : ((mission['current_segment'] ?? status['mission_current_id'])
                    as num?)
                ?.toInt(),
      completedSegments:
          ((mission['completed_segments'] ?? status['mission_completed'])
                  as num?)
              ?.toInt() ??
          0,
      totalSegments: totalSegments,
      error: (mission['error'] ?? status['mission_error'] ?? '').toString(),
      planGeneration: planGeneration,
      prepared: prepared,
      preparedFile: preparedFile.isEmpty && prepared ? fileName : preparedFile,
      preparedGeneration: preparedGeneration,
    );
  }

  final String stage;
  final bool running;
  final bool paused;
  final bool active;
  final bool terminal;
  final String fileName;
  final int? currentSegment;
  final int completedSegments;
  final int totalSegments;
  final String error;
  final int planGeneration;
  final bool prepared;
  final String preparedFile;
  final int preparedGeneration;
}

bool missionStateBelongsToDrawing({
  required String selectedFile,
  required String missionFile,
}) {
  final selected = selectedFile.trim();
  final reported = missionFile.trim();
  if (selected.isEmpty || reported.isEmpty) return false;
  return selected == reported;
}

String missionStageForDrawing({
  required String selectedFile,
  required String missionFile,
  required String stage,
}) {
  return missionStateBelongsToDrawing(
        selectedFile: selectedFile,
        missionFile: missionFile,
      )
      ? stage
      : 'idle';
}

bool missionIsPreparedForDrawing({
  required String selectedFile,
  required String missionFile,
  required String stage,
  required int totalSegments,
  required bool prepared,
  required String preparedFile,
  required int planGeneration,
  required int preparedGeneration,
}) {
  return missionStageForDrawing(
            selectedFile: selectedFile,
            missionFile: missionFile,
            stage: stage,
          ) ==
          'ready' &&
      totalSegments > 0 &&
      prepared &&
      preparedFile.trim() == selectedFile.trim() &&
      preparedGeneration == planGeneration;
}

bool missionStatusIsCurrentGeneration({
  required int expectedGeneration,
  required int actualGeneration,
}) {
  return expectedGeneration <= 0 || actualGeneration >= expectedGeneration;
}

enum MissionPrimaryAction { plan, execute, retry }

MissionPrimaryAction missionPrimaryActionFor({
  required String stage,
  required int totalSegments,
}) {
  if (MissionStatus.terminalStages.contains(stage)) {
    return MissionPrimaryAction.retry;
  }
  if (stage == 'ready' && totalSegments > 0) {
    return MissionPrimaryAction.execute;
  }
  return MissionPrimaryAction.plan;
}
