{
  description = "ssh-hopper: SSH client configuration for your EC2 instances";

  inputs = {
    # A release branch, so `nix flake update` moves the lock to its latest
    # revision.  Change the branch at each NixOS release.
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
  };

  outputs = { self, nixpkgs }:
  let
    systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
    forAllSystems = f: nixpkgs.lib.genAttrs systems
      (system: f nixpkgs.legacyPackages.${system});

    # The version hatch reads from __init__.py, so the package and the
    # wheel hatch builds agree.
    version = builtins.head (builtins.match
      ".*__version__ = \"([^\"]+)\".*"
      (builtins.readFile ./src/ssh_hopper/__init__.py));

    src = nixpkgs.lib.fileset.toSource {
      root = ./.;
      fileset = nixpkgs.lib.fileset.unions [
        ./COPYING
        ./contrib
        ./pyproject.toml
        ./README.md
        ./src
        ./tests
      ];
    };

    sshHopperFor = pkgs: pkgs.python3.pkgs.buildPythonApplication {
      pname = "ssh-hopper";
      inherit version src;
      pyproject = true;
      build-system = [ pkgs.python3.pkgs.hatchling ];
      # pyproject.toml's dependencies, from nixpkgs, so they move with
      # flake.lock like everything else.
      dependencies = with pkgs.python3.pkgs; [ argcomplete boto3 ];
      # Shell completion, from argcomplete's script for each shell, where
      # bash, zsh and fish look for it: on NixOS and with home-manager,
      # installing the package is all it needs.
      nativeBuildInputs = [
        pkgs.installShellFiles
        pkgs.python3.pkgs.argcomplete
      ];
      postInstall = ''
        installShellCompletion --cmd ssh-hopper \
          --bash <(register-python-argcomplete --shell bash ssh-hopper) \
          --zsh <(register-python-argcomplete --shell zsh ssh-hopper) \
          --fish <(register-python-argcomplete --shell fish ssh-hopper)
      '';
      # The whole test suite runs as part of the build, the signature
      # tests included.
      nativeCheckInputs = (with pkgs.python3.pkgs; [ moto pytestCheckHook ])
        ++ [ pkgs.gnupg pkgs.openssh ];
      pythonImportsCheck = [ "ssh_hopper" ];
      meta = {
        description = "SSH client configuration, with trusted host keys, for EC2 instances";
        homepage = "https://github.com/sitepoint/ssh-hopper";
        license = pkgs.lib.licenses.gpl3Plus;
        mainProgram = "ssh-hopper";
      };
    };
  in {
    packages = forAllSystems (pkgs: rec {
      ssh-hopper = sshHopperFor pkgs;
      default = ssh-hopper;
    });

    apps = forAllSystems (pkgs: {
      default = {
        type = "app";
        program = "${self.packages.${pkgs.stdenv.hostPlatform.system}.default}/bin/ssh-hopper";
      };
    });

    devShells = forAllSystems (pkgs: {
      # hatch for the checks and tests; see CONTRIBUTING.md.
      default = pkgs.mkShell {
        packages = [ pkgs.hatch pkgs.python3 ];
      };
    });

    checks = forAllSystems (pkgs:
    let
      ssh-hopper = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
    in {
      # The package's own build runs the tests.
      default = ssh-hopper;

      # The installed completion scripts, as a shell uses them: bash's
      # is sourced and asked to complete "ssh-hopper li", and zsh's and
      # fish's must be where those shells look.
      completion = pkgs.runCommand "ssh-hopper-completion" {
        nativeBuildInputs = [ pkgs.bashInteractive ssh-hopper ];
      } ''
        share=${ssh-hopper}/share
        test -f $share/zsh/site-functions/_ssh-hopper
        test -f $share/fish/vendor_completions.d/ssh-hopper.fish
        bash -ec '
          source "$1"
          COMP_WORDS=(ssh-hopper li)
          COMP_CWORD=1
          COMP_TYPE=9
          COMP_LINE="ssh-hopper li"
          COMP_POINT=''${#COMP_LINE}
          function=$(complete -p ssh-hopper | sed "s/.* -F \([^ ]*\) .*/\1/")
          "$function" ssh-hopper li ssh-hopper
          test "''${COMPREPLY[*]}" = "list "
        ' completion $share/bash-completion/completions/ssh-hopper.bash
        touch $out
      '';
    });
  };
}
