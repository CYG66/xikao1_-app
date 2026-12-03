part of '../main.dart';

/// 应用内统一品牌标识，复用 Android 桌面图标资源。
class AppLogo extends StatelessWidget {
  const AppLogo({super.key, this.size = 32, this.showWordmark = false});

  final double size;
  final bool showWordmark;

  @override
  Widget build(BuildContext context) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(showWordmark ? 10 : size * 0.22),
      child: ColoredBox(
        color: Colors.white,
        child: showWordmark
            ? Image.asset(
                'assets/homebot.png',
                width: size,
                height: size,
                fit: BoxFit.contain,
              )
            : ClipRect(
                child: SizedBox(
                  width: size,
                  height: size,
                  child: Align(
                    alignment: Alignment.topCenter,
                    child: Image.asset(
                      'assets/homebot.png',
                      width: size * 1.4,
                      height: size * 1.16,
                      fit: BoxFit.contain,
                    ),
                  ),
                ),
              ),
      ),
    );
  }
}

// -----------------------------------------------------------------------------
// 业务页面与页面级导航
// -----------------------------------------------------------------------------

/// 可重复拖动并自动吸附屏幕边缘的智能助手悬浮球。
class _DraggableAgentBall extends StatefulWidget {
  const _DraggableAgentBall({required this.onTap});

  final VoidCallback onTap;

  @override
  State<_DraggableAgentBall> createState() => _DraggableAgentBallState();
}

class _DraggableAgentBallState extends State<_DraggableAgentBall> {
  static const double hitSize = 64;
  static const double visualSize = 48;
  static const double edgeInset = 12;
  Offset? position;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= 840;
        final fallback = Offset(
          constraints.maxWidth - hitSize - edgeInset,
          wide
              ? (constraints.maxHeight - hitSize) / 2
              : constraints.maxHeight - hitSize - edgeInset,
        );
        final raw = position ?? fallback;
        final current = Offset(
          raw.dx.clamp(edgeInset, constraints.maxWidth - hitSize - edgeInset),
          raw.dy.clamp(edgeInset, constraints.maxHeight - hitSize - edgeInset),
        );
        return Stack(
          children: [
            Positioned(
              left: current.dx,
              top: current.dy,
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: widget.onTap,
                onPanUpdate: (details) => setState(() {
                  final last = position ?? current;
                  position = Offset(
                    (last.dx + details.delta.dx)
                        .clamp(
                          edgeInset,
                          constraints.maxWidth - hitSize - edgeInset,
                        )
                        .toDouble(),
                    (last.dy + details.delta.dy)
                        .clamp(
                          edgeInset,
                          constraints.maxHeight - hitSize - edgeInset,
                        )
                        .toDouble(),
                  );
                }),
                onPanEnd: (_) {
                  setState(() {
                    final last = position ?? current;
                    position = Offset(
                      last.dx < constraints.maxWidth / 2
                          ? edgeInset
                          : constraints.maxWidth - hitSize - edgeInset,
                      last.dy,
                    );
                  });
                },
                child: SizedBox(
                  width: hitSize,
                  height: hitSize,
                  child: Center(
                    child: Tooltip(
                      message: '智能助手',
                      child: Material(
                        color: Colors.transparent,
                        child: Ink(
                          width: visualSize,
                          height: visualSize,
                          decoration: BoxDecoration(
                            color: const Color(0xff16a66a),
                            shape: BoxShape.circle,
                            border: Border.all(color: Colors.white, width: 2),
                            boxShadow: const [
                              BoxShadow(
                                color: Color(0x260f172a),
                                blurRadius: 12,
                                offset: Offset(0, 4),
                              ),
                            ],
                          ),
                          child: const AppLogo(size: visualSize),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}
