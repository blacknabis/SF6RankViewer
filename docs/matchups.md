# 실전 대응과 기술별 반격

**수집/연결 관리 → 직전 상대 공략 → 뷰어에 공략 표시**를 켜세요. OBS 없이 복습할 수 있습니다. 뷰어에서 직접 고른 캐릭터와 세부 조건은 방송에 공유되지 않습니다. 별도 OBS 공략 옵션을 켜면 마지막으로 수집한 상대의 핵심 3줄이 방송에 표시됩니다.

## 대기 시간에 빠르게 보기

**핵심 → 이것만 기억하기**에 압박, 반격, 주의점이 한 줄씩 나옵니다. 아래로 스크롤하면 패치 요약과 대표 기본기를 볼 수 있습니다.

![야스민 대전 후 세 줄 요약](matchups-brief.png)

## 한 경기 뒤 복습하기

1. **실전 대응**에서 자동으로 선택된 상대와 내 캐릭터를 확인합니다. 전적 서버가 늦으면 이전 경기가 보일 수 있습니다. 수집 전이라도 양쪽 캐릭터를 직접 고를 수 있습니다.
2. **막고 반격**은 막은 기술의 가드 불리만큼 시간을 줬을 때 가능한 내 기본기를 보여 줍니다. 처음에는 빠른 기본기로, 다음에는 더 큰 반격으로 연습하세요. 예를 들어 야스민 OD 탈림은 가드 −12F입니다. 장기에프의 앉아 약발은 발동 4F라 8F 여유가 있습니다. 앉아 강펀은 발동 11F라 1F 여유가 있고, 앉아 강발은 12F라 최속 입력이 필요합니다. 각 기술이 닿는지 따로 확인하세요.
3. **압박을 막았다면**은 상대가 최속 기본기를 캔슬 없이 잇는 경우를 계산합니다. 가드 +1F에서 상대가 4F를 누르면 다음 타격 전 빈틈은 2F입니다. 내 4F는 늦습니다. 잡기, 이동, 딜레이, 드라이브 러시, 번아웃은 따로 확인하세요.
4. **내가 잡혀서 다운됐다면**과 **상대 기상 시 경계할 기술**을 구분하세요. 첫 카드는 상대가 잡기 뒤에 고를 수 있는 공격입니다. 다음 카드는 내가 공격할 때 상대가 노릴 기상기 한 가지입니다. 대공 무적, 아머, 반격기에는 각자 적용 조건이 있습니다.
5. **기술별 반격**에서 상대의 기술을 더 찾아보세요. 류를 고르고 필살기와 무적·아머·반격기 필터를 켠 뒤 `승룡권`을 검색하면 일반판과 OD판을 비교할 수 있습니다. `623PP`는 OD판입니다. 같은 입력의 강화·홀드·파생이 여럿이면 해당 단계와 조건을 확인하세요.

![직전 상대 야스민에 대한 장기에프의 대응 예시](matchups-v2.9.0.png)

## 프레임 검색

**기술별 반격**과 **프레임표** 양쪽에서 같은 검색어를 사용할 수 있습니다. 새 경기 ID가 들어오면 상대와 내 캐릭터가 모두 자동 선택으로 돌아갑니다. 같은 경기의 전적이나 MR만 갱신할 때는 수동 선택을 유지합니다.

| 입력 | 찾을 수 있는 기술 |
|---|---|
| `발동 4F` | 처음 발동하는 순간이 4F인 기술 |
| `가드 -4` | 상대가 공격하고 내가 가드했을 때 상대가 정확히 −4F인 기술 |
| `히트 +5` | 히트 시 공격자가 +5F인 기술. 다운 시간은 제외 |
| `확반 6F` | 발동 6F 기술로 반격할 수 있는 상대 가드 −6F 이하의 기술 |

공백과 마지막 F는 생략할 수 있습니다. 프레임표의 기본 수치와 괄호 안 별도 유불리는 각각 검색됩니다. 조건별 수치는 해당 조건을 만족할 때만 적용됩니다. 예를 들어 고우키 서서 강발은 기본 +3F와 2타 헛침 −13F가 함께 표시됩니다. **반격 후보** 필터와 `가드 +3`을 동시에 적용하면 이 기술은 제외됩니다.

![확반 10F 검색 후 야스민 앉아 강발에 대한 사가트의 반격 후보](matchups-search.png)

## 조건에 따라 결과가 달라질 때

**기술별 반격 → 상황 → 조건별 가드**에서 가드한 타수나 거리를 나눠 볼 수 있습니다. 예를 들어 야스민 SA2 중 `4KK`는 첫 타만 막으면 야스민이 −3F, 두 번째 타를 막으면 +2F입니다. 두 번째 경우에는 바로 약공격을 내밀면 상대의 빠른 타격에 집니다. [야스민 기술표](https://www.streetfighter.com/6/ko-kr/character/yasmine/frame)와 [사가트 조정 내용](https://www.streetfighter.com/6/buckler/ko-kr/battle_change/20261217/sagat)도 참고하세요.

- **상대 이득**과 **반격 후보**는 조건 중 하나라도 맞으면 검색됩니다. 고우키 서서 강발처럼 두 필터에 모두 나오는 기술은 어떤 타격을 막았는지 보고 해당 줄을 읽으세요.
- 20개 항목 중 공식 기술표와 패치에서 구분한 6개 외에 14개 기본기의 조건별 참고값은 [FAT](https://fullmeter.com/fatonline/)로 표시합니다. 아직 트레이닝에서 직접 재현하지 않은 수치가 포함됩니다.
- 기술은 한 번에 12개씩 표시됩니다. **더 보기**로 이어서 읽고 맨 아래에서 **목록 처음으로**를 누르세요. 내 캐릭터를 바꾸면 목록을 그대로 두고 추천을 다시 계산합니다.

## 반격 후보 읽기

| 표시 | 선택 기준 |
|---|---|
| 안정 | 입력 여유가 가장 큰 지상 기본기. 동률이면 필살기 캔슬 가능 여부와 사거리를 비교 |
| 최대 기본 대미지 | 가능한 기본기 중 캡콤 표기 대미지가 가장 높은 기술. 다단기는 전타 기준이며 콤보와 각종 보정은 계산에서 제외 |
| 긴 리치 | 공식 발동과 FAT 발동이 일치하는 기술 중 사거리 첫 수치가 가장 긴 후보. 밀림과 자세는 별도 검증 필요 |

거리에 쓸 수 있는 값은 384개 중 378개입니다. 혼다의 서서 강펀은 첫 지속이 공중 상대에게만 닿는다는 FAT 설명을 반영해 지상 반격을 9F부터 계산합니다. `C`는 필살기 캔슬, `SA`는 슈퍼 아츠 캔슬, `*`는 조건이 붙은 표기입니다. 상대가 캔슬하면 원래 기술의 가드 불리만으로 반격을 결정할 수 없습니다.

다단 기본기 16개는 **전타 기준**으로 표시합니다. 공격 판정이 나뉘는 혼다 앉아 강발은 앞뒤 판정을 구별합니다. 자세와 거리 등에 주의할 기본기 27개에는 [FAT](https://fullmeter.com/fatonline/)의 조건을 요약했습니다. 예를 들어 사가트 서서 강발은 전타 대미지 900이지만 앉아 가드하면 2타가 빗나갈 수 있습니다. 가드 상황과 실제 반격 히트는 구분해서 연습하세요.

## 반격을 검증하는 방법

- 일반 상태에서 상대에게 기술을 녹화하고 끝난 뒤 즉시 가드하게 하세요. 내 가드 후 리버설로 추천 기본기를 설정하고 퍼니시 카운터가 표시되는지 확인합니다.
- 같은 기술을 밀착과 끝거리에서 각각 막아 보세요. 뒤로 밀려 짧은 기본기가 닿지 않거나 공격 지속 후반이 닿으면 반격이 달라집니다. 돌진기와 투사체는 특히 주의하세요.
- 추가타까지 쓰는 녹화와 멈추는 녹화를 무작위로 돌려 보세요. 파생을 생략했을 때의 반격을 무조건 누르면 추가타에 맞을 수 있습니다.
- 기상 루트는 해당 위치에서 제자리 낙법과 뒤낙법, 최속 기본기, 가드, 무적기를 나누어 시험하세요. 아래 외부 기록은 직접 실측한 셋업과 구분합니다.

## 수치와 출처

12월 17일 패치 대상 32명을 기준으로 정리했습니다. 캡콤의 기술표에서 기본기 614개, 특수기 316개, 필살기 993개, SA 200개, 잡기 79개를 가져왔습니다. 총 2,202개는 파생, 모으기, 공중판과 단계별 수치를 따로 센 항목 수입니다. 공통 시스템 기술은 제외했습니다. 공식 기술표는 이후에도 변경될 수 있습니다.

- 발동·가드·공격 판정과 주요 무적 구간은 아래 공식 표를 기준으로 합니다. 공격 판정은 발동 후 지속하는 구간입니다. 여러 구간이 있는 기술은 전체 범위와 세부 구간이 병기될 수 있습니다. `D`는 다운, `[4]`와 `[2]`는 모으기입니다. 무적 설명은 주요 구간만 요약했습니다. 한국어 표기는 검색용 번역과 약칭이며 원어로도 검색할 수 있습니다.
- 프레임상 반격은 첫 지속, 일반 가드, 추가타·캔슬 없음, 최속 입력과 사거리 안을 전제로 합니다. 가드 수치가 없거나 범위로 주어진 기술은 자동 추천에서 제외합니다. 4F 첫 타의 실제 사거리와 자세 상성은 게임에서 확인해야 합니다.
- 잡기 후 이득과 압박 루트는 [dood 잡기 후 상황표](https://dood.gg/ja/ストリートファイター6/投げ後状況/), [かくぶろ 셋업 공략](https://takukakugamer.com/category/setup/), [FAT](https://github.com/D4RKONION/FAT)를 대조했습니다. 에드의 앞잡기는 구 FAT의 +34F 대신 [조정 이력](https://sorehododemonai-gamer-a.hatenablog.com/entry/2024/11/12/163426)과 대시 후 +5F 기록에 맞는 +24F를 반영했습니다. 아르준은 [별도 실전 기록](https://note.com/dos236236/n/n058ae738d1e2)을 함께 확인했습니다.
- 상대가 실제로 사용한 기술을 추적하거나 새 데이터를 실시간으로 다운로드하지 않습니다. 모든 기상 루트의 최신 게임 빌드 검증이 끝난 것은 아닙니다.

| 상대 | 대표 압박 | 반격 연습 | 캡콤 기술표 | 잡기 후 참고 자료 |
| --- | --- | --- | --- | --- |
| 루크 | 앉아 중펀 +1F | OD 플래시 너클 -22F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/luke/frame) | [かくぶろ](https://takukakugamer.com/sf6-luke-setup/) |
| 제이미 | 서서 중펀 +2F | 강 유취권 3타 -13F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/jamie/frame) | [かくぶろ](https://takukakugamer.com/sf6-jamie-setup/) |
| 마농 | 레베랑스 +1F | 강 데가제 -10F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/manon/frame) | dood 잡기 후 상황표 |
| 킴벌리 | 서서 강발 +3F | 질주 하단 슬라이딩 -12F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/kimberly/frame) | dood 잡기 후 상황표 |
| 마리사 | 강 팔랑크스 +3F | 중펀 타깃 2타 -8F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/marisa/frame) | dood 잡기 후 상황표 |
| 릴리 | 바람 보유 강 스파이어 +1F | 바람 없는 강 스파이어 -8F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/lily/frame) | dood 잡기 후 상황표 |
| JP | 강 스트리보그 +4F | 질란트 중단 마무리 -4F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/jp/frame) | dood 잡기 후 상황표 |
| 주리 | 서서 중펀 +2F | 강 풍파인 -8F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/juri/frame) | dood 잡기 후 상황표 |
| 디제이 | 와닝 문 +2F | 강 머신건 어퍼 -19F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/deejay/frame) | [かくぶろ](https://takukakugamer.com/sf6-deejay-setup/) |
| 캐미 | 강 액셀 스핀 너클 +3F | 강 스파이럴 애로우 -12F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/cammy/frame) | dood 잡기 후 상황표 |
| 류 | 서서 강발 +3F | 뒤 강발 도끼차기 -4F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/ryu/frame) | [かくぶろ](https://takukakugamer.com/sf6-ryu-setup/) |
| 에드먼드 혼다 | OD 백관 떨어뜨리기 +2F | OD 슈퍼 박치기 -20F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/ehonda/frame) | dood 잡기 후 상황표 |
| 블랑카 | 와일드 에지 +2F | 강 버티컬 롤링 -27F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/blanka/frame) | [かくぶろ](https://takukakugamer.com/sf6-blanka-setup/) |
| 가일 | 스피닝 백 너클 +3F | 강 서머솔트 킥 -32F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/guile/frame) | dood 잡기 후 상황표 |
| 켄 | 강 용미각 +1F | OD 용미각 -9F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/ken/frame) | [かくぶろ](https://takukakugamer.com/sf6-ken-setup/) |
| 춘리 | 발경 +1F | 강 스피닝 버드 킥 -18F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/chunli/frame) | [かくぶろ](https://takukakugamer.com/sf6-chun-li-setup/) |
| 장기에프 | 헤드버트 +4F | 더블 래리어트 -12F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/zangief/frame) | dood 잡기 후 상황표 |
| 달심 | OD 요가 블래스트 +0F | 긴 슬라이딩 -16F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/dhalsim/frame) | dood 잡기 후 상황표 |
| 라시드 | 앉아 중펀 +1F | 강 이글 스파이크 -36F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/rashid/frame) | dood 잡기 후 상황표 |
| A.K.I. | 추우 +2F | 강 사두편 -20F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/aki/frame) | dood 잡기 후 상황표 |
| 에드 | 서서 강발 +4F | 강 사이코 블리츠 -12F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/ed/frame) | [かくぶろ](https://takukakugamer.com/sf6-ed-setup/) |
| 고우키 | 서서 중펀 +1F | 중펀 타깃 2타 -6F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/gouki_akuma/frame) | dood 잡기 후 상황표 |
| 베가 | 이블 니 +1F | 강 더블 니 프레스 -4F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/vega_mbison/frame) | dood 잡기 후 상황표 |
| 테리 | 라운드 웨이브 +5F | 강 파워 차지 -16F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/terry/frame) | dood 잡기 후 상황표 |
| 마이 | 모은 OD 화접선 +12F | 강 필살인봉 -13F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/mai/frame) | [かくぶろ](https://takukakugamer.com/sf6-mai-setup/) |
| 엘레나 | 서서 중발 +1F | 슬라이드 -10F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/elena/frame) | [かくぶろ](https://takukakugamer.com/sf6elena-setup/) |
| 사가트 | 서서 중펀 +2F | 강 타이거 니 크러시 -5F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/sagat/frame) | [かくぶろ](https://takukakugamer.com/sf6-sagat-setup/) |
| C. 바이퍼 | 서서 중펀 +1F | 강 선더 대시 -24F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/cviper/frame) | dood 잡기 후 상황표 |
| 알렉스 | 플래시 촙 +2F | OD 플래시 촙 -4F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/alex/frame) | [かくぶろ](https://takukakugamer.com/sf6-alex-setup/) |
| 잉그리드 | 선 플레어 Lv.2 +4F | 강 선라이즈 -25F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/ingrid/frame) | [かくぶろ](https://takukakugamer.com/st6-ingrid-setup/) |
| 야스민 | 강화 OD 아론 막타 +1F | OD 탈림 -12F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/yasmine/frame) | [かくぶろ](https://takukakugamer.com/sf6-yasmine-setup/) |
| 아르준 | 강 대의의 거완 +2F | 강 디바인 필러 -6F | [공식 표](https://www.streetfighter.com/6/ko-kr/character/arjun/frame) | [かくぶろ](https://takukakugamer.com/sf6-arjun-setup/) |
